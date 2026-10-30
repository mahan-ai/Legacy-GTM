"""Copy Book, step 1: a READ-ONLY snapshot of the Outreach Copy sheet.

    python3 loops/sales-hook-magnet/review/copy-book/fetch.py <snapshot dir>

Reads the 4 tabs the export reads (Hooks, Lead magnets, Hook x magnet,
Follow-up assets) with `~/bin/gsheets get` (crm@, values GET only) and
writes them into <snapshot dir> as `hooks.json`, `magnets.json`,
`matrix.json`, `assets.json` (the raw rows, the shape
`tools.ingest.outreach_copy.read_sheet` returns) plus `meta.json`. Also the
optional 'Email 1 by pair' tab as `pair_emails.json` (Luka 2026-10-30); a
sheet without that tab is recorded in meta.json `absent`, never an error.

Never writes the sheet: the only gsheets verb this file can run is `get`.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone

SHEET_ID = '1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8'
GSHEETS = os.path.expanduser('~/bin/gsheets')
# snapshot file key -> sheet tab (keys = outreach_copy.RANGES keys)
TABS = {'hooks': 'Hooks', 'magnets': 'Lead magnets', 'matrix': 'Hook x magnet',
        'assets': 'Follow-up assets'}
# Read when present; a failed read of these is recorded, not raised.
OPTIONAL_TABS = {'pair_emails': 'Email 1 by pair'}
WIDTH = 'A1:AZ300'


def a1(tab: str) -> str:
    return f"'{tab}'!{WIDTH}"


def get_argv(tab: str) -> list[str]:
    """The one command this file runs per tab: a values GET, nothing else."""
    return [GSHEETS, 'get', SHEET_ID, a1(tab)]


def read_tab(tab: str, runner=subprocess.run) -> list:
    argv = get_argv(tab)
    assert argv[1] == 'get', 'fetch.py only ever reads'
    proc = runner(argv, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(f'gsheets get {tab!r} failed ({proc.returncode}): '
                           f'{(proc.stderr or proc.stdout or "").strip()[:300]}')
    rows = json.loads(proc.stdout or '[]')
    if not isinstance(rows, list):
        raise RuntimeError(f'gsheets get {tab!r}: expected a list of rows')
    return rows


def fetch(out_dir: str, runner=subprocess.run) -> dict:
    os.makedirs(out_dir, exist_ok=True)
    counts = {}
    for key, tab in TABS.items():
        rows = read_tab(tab, runner)
        with open(os.path.join(out_dir, f'{key}.json'), 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)
        counts[key] = len(rows)
    absent = {}
    for key, tab in OPTIONAL_TABS.items():
        try:
            rows = read_tab(tab, runner)
        except RuntimeError as err:
            absent[key] = str(err)[:200]
            continue
        with open(os.path.join(out_dir, f'{key}.json'), 'w', encoding='utf-8') as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)
        counts[key] = len(rows)
    meta = {'sheet_id': SHEET_ID, 'tabs': {**TABS, **OPTIONAL_TABS}, 'range': WIDTH, 'rows': counts,
            'absent': absent, 'fetched_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}
    with open(os.path.join(out_dir, 'meta.json'), 'w', encoding='utf-8') as f:
        json.dump(meta, f, indent=1)
    return meta


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0].startswith('-'):
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    meta = fetch(argv[0])
    rows = ' · '.join(f"{meta['tabs'][k]} {n}" for k, n in meta['rows'].items())
    rows += ''.join(f" · {meta['tabs'][k]} absent" for k in meta['absent'])
    print(f"snapshot {argv[0]} · {meta['fetched_at']} · rows: {rows}")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
