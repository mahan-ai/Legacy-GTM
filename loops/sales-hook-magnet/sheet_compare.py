#!/usr/bin/env python3
"""
sheet_compare.py — F2.7: prove the loop never edited a cell of one of
Luka's rows in the Outreach Copy sheet.

Read-only, stdlib only, no network, no subprocess. Diffs two directories of
sheet snapshots (saved before and after a sheet write) and reports every
changed cell, classed as either an allowed loop change (a TEST row, a TEST
matrix row or column, a new section row, a new header cell) or a change to
one of Luka's cells.

USAGE:
    python3 loops/sales-hook-magnet/sheet_compare.py <before_dir> <after_dir>

Each dir holds one JSON file per tab, named exactly:
    Hooks.json, Lead magnets.json, Hook x magnet.json, Follow-up assets.json
— the raw stdout of `~/bin/gsheets get <sheet> <RANGE>`: a JSON 2D array of
strings. Trailing empty cells and trailing empty rows are omitted by that
tool, so rows are ragged (a missing cell reads as '').

Keying (never by position — see CONTEXT.md §2.4, §3.2, §9.2):
  - Hooks, Lead magnets, Follow-up assets: the header row is the first row
    whose column A is '#'. Columns are keyed by normalised header name
    (lowercase, drop every '(...)' group, collapse spaces/'_'/'-', strip —
    the same rule as tools/planner/sheet.py's `_norm_header` plus the
    paren-drop). A header that appears twice (same normalised name) is a
    hard error (exit 2), never a silent shadow. Rows are keyed by column A
    (the id). A row with a blank column A is a section row, keyed
    `section:<column B>#<k>` (the k-th row with that exact B text in the
    tab). A row above the header is keyed `pre:<i>`.
  - Hook x magnet: row 1 is the section-label row, keyed `matrix-sections`.
    Row 2 is the header ('#', 'Hook', then one column per magnet labelled
    '<id> · <name>'). A magnet column is keyed by its id (the text before
    ' · ', with any leading 'M'/'m' dropped -- see below). Rows below
    row 2 are keyed by column A as above.
  - A column index that has no header at all in EITHER snapshot (an
    off-by-one write: the header lands in column N, the row's value lands
    in column O) is still diffed, keyed positionally as `col<idx>` — never
    silently skipped just because it has no name to key by.

A TEST row/column is one whose id is >= 90 (hooks 'H90'.., magnets and
assets '90'..). A magnet id (a Lead magnets row id or a Hook x magnet
column id) also accepts one optional leading 'M'/'m' ('M90' same as
'90') — Luka renamed the sheet's TEST magnets 90-93 to M90-M93,
2026-10-28, the same normalisation tools/ingest/outreach_copy.py applies
at parse time — so a TEST magnet keyed '90' in one snapshot and 'M90' in
another both read as magnet id 90, a TEST id either way. Hook ids and
asset ids take no such prefix. Every TEST row's name cell (column B)
must start 'TEST · ' — a TEST-numbered row that doesn't is a hard error
(exit 1).

Every cell of every non-TEST row counts as Luka's (including his cells in
a newly appended column, such as Signal on Hooks or Link on Follow-up
assets, and his cells in a column with no header at all — such a cell is
a violation only if it is non-empty after). In the matrix, a cell counts
as Luka's only if both its row and its column are non-TEST (an unheaded
matrix column is always treated as non-TEST: there is no id to prove
otherwise). A missing cell reads as ''. A row present before but gone
after is a violation on every one of its non-empty cells; a brand new row
that is not a TEST row and not a well-formed new section row is a
violation on every one of its non-empty cells.

Allowed, never counted as Luka's: cells in a TEST row, a TEST matrix row
or a TEST matrix column (including that column's own header cell); a new
section row (blank column A, a label in column B, nothing else cell);
a new, non-empty matrix-sections cell sitting above a TEST column (a new
matrix section cell); a header cell whose normalised name is new.
"""
from __future__ import annotations

import json
import os
import re
import sys

ROW_TABS = ('Hooks', 'Lead magnets', 'Follow-up assets')
MATRIX_TAB = 'Hook x magnet'
ALL_TABS = ('Hooks', 'Lead magnets', MATRIX_TAB, 'Follow-up assets')

MIDDOT = '·'
TEST_NAME_PREFIX = f'TEST {MIDDOT} '

# The id pattern per tab/label, used both to recognise a TEST id (number
# >= 90) and to require its name cell when scanning rows. The matrix tab's
# own rows are hook rows, so it uses the Hooks pattern. 'Lead magnets'
# accepts one optional leading 'M'/'m' before the digits (M90 -> 90): Luka
# renamed the sheet's TEST magnets 90-93 to M90-M93, 2026-10-28, and this
# is a Lead magnets row id, so it takes the same optional prefix as
# `_normalize_magnet_id` in tools/ingest/outreach_copy.py. 'Follow-up
# assets' ids take no such prefix.
ID_PATTERN = {
    'Hooks': r'H(\d+)',
    MATRIX_TAB: r'H(\d+)',
    'Lead magnets': r'[Mm]?(\d+)',
    'Follow-up assets': r'(\d+)',
}


class SheetCompareError(RuntimeError):
    """A missing or unparseable input file, or a structurally unreadable
    tab. The caller exits 2 on this."""


class TestNameError(RuntimeError):
    """A TEST-numbered row's name cell doesn't start 'TEST · '. The caller
    exits 1 on this, before any diff is attempted."""


# --------------------------------------------------------------- helpers


def norm_header(text) -> str:
    """lowercase; drop every '(...)' group, anywhere in the text, not only
    a trailing one; collapse runs of whitespace, '_' and '-' into a single
    space; strip. CONTEXT.md §3.2: 'the same rule as tools/planner/sheet.py
    (_norm_header, :419)' plus the paren-drop it calls for in the same
    bullet — sheet.py's own `_norm_header` only does the space/underscore/
    hyphen collapse, so both passes are applied here."""
    t = str(text or '').strip().lower()
    t = re.sub(r'\([^)]*\)', '', t)
    t = re.sub(r'[\s_\-]+', ' ', t)
    return t.strip()


def _cell(row, idx) -> str:
    """The cell at `idx` in `row`, or '' if the row is None, the index is
    None, or the row is shorter than `idx` (a trailing-omitted cell)."""
    if row is None or idx is None:
        return ''
    if 0 <= idx < len(row):
        v = row[idx]
        return '' if v is None else str(v)
    return ''


def _trunc(s: str) -> str:
    s = str(s)
    return s if len(s) <= 60 else s[:60]


def is_test_id(label: str, key: str):
    """(is_test, number) for a row key against `label`'s id pattern, or
    (False, None) when the key isn't an id at all (a section: or pre: key,
    or the literal 'header' / 'matrix-sections')."""
    pattern = ID_PATTERN.get(label)
    if not pattern:
        return False, None
    m = re.fullmatch(pattern, key)
    if not m:
        return False, None
    n = int(m.group(1))
    return n >= 90, n


def is_test_magnet_col(colkey: str) -> bool:
    """True for a magnet column keyed by a TEST id (number >= 90), with an
    optional leading 'M'/'m' accepted and ignored ('M90' same as '90') —
    same normalisation as `magnet_col_id` and `ID_PATTERN['Lead
    magnets']`, so this stays correct even if ever called directly on an
    unnormalised key."""
    m = re.fullmatch(r'[Mm]?(\d+)', colkey)
    return bool(m) and int(m.group(1)) >= 90


def magnet_col_id(label) -> str:
    """The normalised id from a matrix column header like '90 · TEST ·
    Walkthrough link' or 'M90 · TEST · Walkthrough link': the digits
    before the first middle dot (or the leading digits with no middle
    dot), with an optional leading 'M'/'m' stripped first. Luka renamed
    the sheet's TEST magnets 90-93 to M90-M93, 2026-10-28; stripping the
    'M' here means a TEST magnet column headed '90 · ...' in one snapshot
    and 'M90 · ...' in another key identically, so a rename alone is a
    TEST-column change, never a Luka-cell change (same normalisation as
    `_normalize_magnet_id` in tools/ingest/outreach_copy.py)."""
    s = str(label).strip()
    if MIDDOT in s:
        s = s.split(MIDDOT, 1)[0].strip()
    m = re.match(r'^[Mm]?(\d+)', s)
    return m.group(1) if m else s


# ------------------------------------------------------------------ load


def load_tab(dirpath: str, tab: str) -> list:
    path = os.path.join(dirpath, f'{tab}.json')
    if not os.path.isfile(path):
        raise SheetCompareError(f'missing file: {path}')
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise SheetCompareError(f'unparseable file: {path}: {e}')
    if not isinstance(data, list) or not all(isinstance(r, list) for r in data):
        raise SheetCompareError(f'unparseable file: {path}: expected a JSON 2D array of rows')
    return [['' if c is None else str(c) for c in row] for row in data]


def find_header_idx(rows: list):
    for i, row in enumerate(rows):
        if row and str(row[0]).strip() == '#':
            return i
    return None


def header_columns(header_row: list, tab: str, which: str) -> dict:
    """{normalised_key: (idx, raw_text)} for idx >= 1 (column A, the id
    column, is never a comparable column — it's the row key). CONTEXT.md
    §3.2: 'a header that appears twice is an error' — raises
    SheetCompareError rather than silently letting the later column shadow
    the earlier one in the dict. `which` is 'before' or 'after', for the
    error message."""
    cols: dict = {}
    for idx in range(1, len(header_row)):
        raw = header_row[idx]
        if str(raw).strip() == '':
            continue
        key = norm_header(raw)
        if key in cols:
            raise SheetCompareError(
                f"{tab} ({which} dir): header '{raw}' repeats '{cols[key][1]}' "
                f"(both normalise to '{key}')"
            )
        cols[key] = (idx, str(raw))
    return cols


def add_positional_columns(before_cols, after_cols, before_header_row, after_header_row,
                            before_rows, after_rows, start_idx) -> None:
    """Mutate `before_cols`/`after_cols` in place, adding a `col<idx>` entry
    (same literal index both sides) for every column index >= `start_idx`
    that has no header in EITHER snapshot. Without this, a value written
    into a column with no header — an off-by-one on an appended header,
    say, header lands in N but the row is written in O — would never be
    compared at all, and a Luka-row edit there would go undetected. F2.7:
    'every cell of a non-TEST row counts as Luka's', headed or not, so
    these columns are diffed too, just keyed by position instead of name;
    the existing row/column classification (TEST row, TEST matrix column,
    new section row, LUKA) then applies to them exactly as it does to any
    other column."""
    headed = {v[0] for v in before_cols.values() if v[0] is not None}
    headed |= {v[0] for v in after_cols.values() if v[0] is not None}
    max_len = max([len(r) for r in before_rows] + [len(r) for r in after_rows] + [0])
    for idx in range(start_idx, max_len):
        if idx in headed:
            continue
        key = f'col{idx}'
        before_cols[key] = (idx, _cell(before_header_row, idx))
        after_cols[key] = (idx, _cell(after_header_row, idx))


def scan_rows(rows: list, start: int, label: str, check_names: bool):
    """Ordered [(key, row, kind)] for rows[start:], kind in ('id',
    'section'). Raises TestNameError for a TEST-numbered id row whose name
    cell doesn't start 'TEST · '."""
    out = []
    section_counts: dict = {}
    for row in rows[start:]:
        a = _cell(row, 0).strip()
        if a == '':
            b = _cell(row, 1).strip()
            section_counts[b] = section_counts.get(b, 0) + 1
            out.append((f'section:{b}#{section_counts[b]}', row, 'section'))
            continue
        if check_names:
            is_test, _n = is_test_id(label, a)
            if is_test:
                name = _cell(row, 1)
                if not name.startswith(TEST_NAME_PREFIX):
                    raise TestNameError(
                        f"{label} row {a}: TEST-numbered row name must start "
                        f"'{TEST_NAME_PREFIX}', found '{name}'"
                    )
        out.append((a, row, 'id'))
    return out


def ordered_union(after_scanned, before_scanned):
    """Row-key order: `after`'s top-to-bottom order first (new rows and
    survivors), then any key found only in `before` (a deleted row), in
    `before`'s own order."""
    out, seen = [], set()
    for key, _row, _kind in after_scanned:
        if key not in seen:
            out.append(key)
            seen.add(key)
    for key, _row, _kind in before_scanned:
        if key not in seen:
            out.append(key)
            seen.add(key)
    return out


def col_order(before_cols: dict, after_cols: dict):
    """Column keys, ordered by their position in `after` (new and shared
    columns) then by their position in `before` (a removed column)."""
    keys = set(before_cols) | set(after_cols)

    def pos(k):
        if k in after_cols:
            return (0, after_cols[k][0])
        return (1, before_cols[k][0])

    return sorted(keys, key=pos)


# ------------------------------------------------------------- row tabs


def diff_pre_rows(tab, before_rows, hb, after_rows, ha, lines_out, counts):
    """Rows strictly above the header row, in either snapshot — compared
    position by position since no header exists yet to key them by name."""
    pre_b, pre_a = before_rows[:hb], after_rows[:ha]
    for i in range(max(len(pre_b), len(pre_a))):
        b_row = pre_b[i] if i < len(pre_b) else None
        a_row = pre_a[i] if i < len(pre_a) else None
        width = max(len(b_row or []), len(a_row or []))
        for idx in range(width):
            b_val = _cell(b_row, idx)
            a_val = _cell(a_row, idx)
            if b_val != a_val:
                counts['x'] += 1
                lines_out.append((tab, f'pre:{i}', f'col{idx}', b_val, a_val, 'LUKA'))


def diff_row_tab(tab: str, before_rows: list, after_rows: list, lines_out: list, counts: dict):
    hb, ha = find_header_idx(before_rows), find_header_idx(after_rows)
    if hb is None:
        raise SheetCompareError(f"{tab} (before dir): no header row found (column A == '#')")
    if ha is None:
        raise SheetCompareError(f"{tab} (after dir): no header row found (column A == '#')")

    diff_pre_rows(tab, before_rows, hb, after_rows, ha, lines_out, counts)

    before_cols = header_columns(before_rows[hb], tab, 'before')
    after_cols = header_columns(after_rows[ha], tab, 'after')
    label_key = next((k for k, (idx, _r) in after_cols.items() if idx == 1), None)
    if label_key is None:
        label_key = next((k for k, (idx, _r) in before_cols.items() if idx == 1), None)

    # column A (idx 0) is the row key, never a diffed column
    add_positional_columns(before_cols, after_cols, before_rows[hb], after_rows[ha],
                            before_rows, after_rows, 1)
    cols = col_order(before_cols, after_cols)

    # --- the header row itself ---
    for k in cols:
        b_val = before_cols[k][1] if k in before_cols else ''
        a_val = after_cols[k][1] if k in after_cols else ''
        if b_val == a_val:
            continue
        if k not in before_cols:
            cls = 'new header'
            counts['h'] += 1
            counts['header_names'].append(a_val)
        else:
            cls = 'LUKA'
            counts['x'] += 1
        lines_out.append((tab, 'header', k, b_val, a_val, cls))

    # --- data rows below the header ---
    before_scanned = scan_rows(before_rows, hb + 1, tab, check_names=True)
    after_scanned = scan_rows(after_rows, ha + 1, tab, check_names=True)
    before_map = {k: r for k, r, _kind in before_scanned}
    after_map = {k: r for k, r, _kind in after_scanned}

    for key in ordered_union(after_scanned, before_scanned):
        before_row, after_row = before_map.get(key), after_map.get(key)
        is_section = key.startswith('section:')
        is_test = False
        if not is_section:
            is_test, _n = is_test_id(tab, key)
            if is_test and before_row is None and after_row is not None:
                counts['n'] += 1

        for k in cols:
            b_idx = before_cols[k][0] if k in before_cols else None
            a_idx = after_cols[k][0] if k in after_cols else None
            b_val = _cell(before_row, b_idx) if before_row is not None else ''
            a_val = _cell(after_row, a_idx) if after_row is not None else ''
            if b_val == a_val:
                continue
            if is_section:
                if before_row is None and after_row is not None and k == label_key:
                    cls = 'new section row'
                    counts['k'] += 1
                else:
                    cls = 'LUKA'
                    counts['x'] += 1
            elif is_test:
                cls = 'TEST row'
            else:
                cls = 'LUKA'
                counts['x'] += 1
            lines_out.append((tab, key, k, b_val, a_val, cls))


# --------------------------------------------------------------- matrix


def diff_matrix_tab(before_rows: list, after_rows: list, lines_out: list, counts: dict):
    tab = MATRIX_TAB
    if len(before_rows) < 2 or _cell(before_rows[1], 0).strip() != '#':
        raise SheetCompareError(f"{tab} (before dir): row 2 is not the '#' header row")
    if len(after_rows) < 2 or _cell(after_rows[1], 0).strip() != '#':
        raise SheetCompareError(f"{tab} (after dir): row 2 is not the '#' header row")

    before_header, after_header = before_rows[1], after_rows[1]
    hook_key = norm_header(_cell(after_header, 1)) or norm_header(_cell(before_header, 1)) or 'hook'

    def magnet_cols(header_row):
        cols = {}
        for idx in range(2, len(header_row)):
            raw = header_row[idx]
            if str(raw).strip() == '':
                continue
            cols[magnet_col_id(raw)] = (idx, str(raw))
        return cols

    before_cols = magnet_cols(before_header)
    after_cols = magnet_cols(after_header)
    before_cols[hook_key] = (1 if len(before_header) > 1 else None, _cell(before_header, 1))
    after_cols[hook_key] = (1 if len(after_header) > 1 else None, _cell(after_header, 1))

    # idx 0 is the hook id (the row key), idx 1 is hook_key (already added
    # above): magnet columns proper start at idx 2
    add_positional_columns(before_cols, after_cols, before_header, after_header,
                            before_rows, after_rows, 2)
    cols = col_order(before_cols, after_cols)

    def is_test_col(k):
        return k != hook_key and is_test_magnet_col(k)

    # --- row 1: the matrix-sections row ---
    for k in cols:
        b_val = _cell(before_rows[0], before_cols[k][0] if k in before_cols else None)
        a_val = _cell(after_rows[0], after_cols[k][0] if k in after_cols else None)
        if b_val == a_val:
            continue
        if is_test_col(k) and b_val == '' and a_val != '':
            cls = 'new section row'
            counts['k'] += 1
        else:
            cls = 'LUKA'
            counts['x'] += 1
        lines_out.append((tab, 'matrix-sections', k, b_val, a_val, cls))

    # --- row 2: the header row ---
    for k in cols:
        b_val = before_cols[k][1] if k in before_cols else ''
        a_val = after_cols[k][1] if k in after_cols else ''
        if b_val == a_val:
            continue
        if is_test_col(k):
            cls = 'TEST matrix column'
            counts['m'] += 1
        else:
            cls = 'LUKA'
            counts['x'] += 1
        lines_out.append((tab, 'header', k, b_val, a_val, cls))

    # --- data rows, from row 3 on ---
    before_scanned = scan_rows(before_rows, 2, tab, check_names=True)
    after_scanned = scan_rows(after_rows, 2, tab, check_names=True)
    before_map = {k: r for k, r, _kind in before_scanned}
    after_map = {k: r for k, r, _kind in after_scanned}
    label_key = hook_key

    for key in ordered_union(after_scanned, before_scanned):
        before_row, after_row = before_map.get(key), after_map.get(key)
        is_section = key.startswith('section:')
        is_test_row = False
        if not is_section:
            is_test_row, _n = is_test_id(tab, key)
            if is_test_row and before_row is None and after_row is not None:
                counts['n'] += 1

        for k in cols:
            b_idx = before_cols[k][0] if k in before_cols else None
            a_idx = after_cols[k][0] if k in after_cols else None
            b_val = _cell(before_row, b_idx) if before_row is not None else ''
            a_val = _cell(after_row, a_idx) if after_row is not None else ''
            if b_val == a_val:
                continue
            if is_section:
                if before_row is None and after_row is not None and k == label_key:
                    cls = 'new section row'
                    counts['k'] += 1
                else:
                    cls = 'LUKA'
                    counts['x'] += 1
            elif is_test_row:
                cls = 'TEST matrix row'
                counts['m'] += 1
            elif is_test_col(k):
                cls = 'TEST matrix column'
                counts['m'] += 1
            else:
                cls = 'LUKA'
                counts['x'] += 1
            lines_out.append((tab, key, k, b_val, a_val, cls))


# --------------------------------------------------------------- driver


def run(before_dir: str, after_dir: str):
    """(lines, exit_code) — never raises; every error becomes a one-line
    `ERROR: ...` with exit 2 (load/structure) or exit 1 (TEST naming)."""
    counts = {'x': 0, 'n': 0, 'k': 0, 'h': 0, 'm': 0, 'header_names': []}
    lines_out: list = []

    try:
        tabs = {tab: (load_tab(before_dir, tab), load_tab(after_dir, tab)) for tab in ALL_TABS}
    except SheetCompareError as e:
        return [f'ERROR: {e}'], 2

    try:
        diff_row_tab('Hooks', *tabs['Hooks'], lines_out, counts)
        diff_row_tab('Lead magnets', *tabs['Lead magnets'], lines_out, counts)
        diff_matrix_tab(*tabs[MATRIX_TAB], lines_out, counts)
        diff_row_tab('Follow-up assets', *tabs['Follow-up assets'], lines_out, counts)
    except TestNameError as e:
        return [f'ERROR: {e}'], 1
    except SheetCompareError as e:
        return [f'ERROR: {e}'], 2

    names = ', '.join(counts['header_names'])
    out = [
        f"Luka's cells changed: {counts['x']} {MIDDOT} new TEST rows: {counts['n']} {MIDDOT} "
        f"new section rows: {counts['k']} {MIDDOT} new header cells: {counts['h']} ({names}) {MIDDOT} "
        f"new matrix cells: {counts['m']}"
    ]
    for tab, row_key, col_key, b_val, a_val, cls in lines_out:
        out.append(
            f"{tab} {MIDDOT} {row_key} {MIDDOT} {col_key} {MIDDOT} "
            f"'{_trunc(b_val)}' -> '{_trunc(a_val)}' {MIDDOT} {cls}"
        )

    if counts['x'] > 0:
        out.append(f"FAIL: {counts['x']} of Luka's cells changed")
        return out, 1
    out.append("PASS: Luka's cells unchanged")
    return out, 0


def main(argv) -> int:
    if len(argv) != 3:
        print(
            'USAGE: python3 loops/sales-hook-magnet/sheet_compare.py <before_dir> <after_dir>',
            file=sys.stderr,
        )
        return 2
    lines, code = run(argv[1], argv[2])
    print('\n'.join(lines))
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv))
