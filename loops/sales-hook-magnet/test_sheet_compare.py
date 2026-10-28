"""
Tests for sheet_compare.py (F2.7): prove it tells a loop change from a
change to one of Luka's cells, on real sheet shapes. Stdlib only, no
network, no subprocess (calls `run()` directly):

    python3 loops/sales-hook-magnet/test_sheet_compare.py

Same FAILURES-list style as tools/finder/test_finder.py and
tools/planner/test_sheet_writeback.py. Run as a plain script (not `-m`), so
`sheet_compare` imports from this file's own directory.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import sheet_compare as sc

FAILURES: list[str] = []
_FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'sheet_compare')
_LIVE_DIR = os.path.join(_FIXTURES, 'live')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def check_true(label: str, ok: bool, detail=None) -> None:
    if not ok:
        suffix = f' — {detail!r}' if detail else ''
        FAILURES.append(f"{label}  (false){suffix}")


# ------------------------------------------------------------- fixtures


def load_live() -> dict:
    """{tab: rows} straight from the real-sheet fixture copies (read-only
    samples of the live sheet, 2026-10-26 — see CONTEXT.md §1.4: the
    cached scratchpad dumps are stale, these are not)."""
    return {tab: sc.load_tab(_LIVE_DIR, tab) for tab in sc.ALL_TABS}


def write_dir(tabs: dict) -> str:
    d = tempfile.mkdtemp(prefix='sheet_compare_test_')
    for tab, rows in tabs.items():
        with open(os.path.join(d, f'{tab}.json'), 'w', encoding='utf-8') as f:
            json.dump(rows, f)
    return d


def run_compare(before: dict, after: dict):
    return sc.run(write_dir(before), write_dir(after))


def first_line(lines) -> str:
    return lines[0] if lines else ''


def count_of(lines, needle: str) -> int:
    return sum(1 for ln in lines if needle in ln)


# ------------------------------------------------------- building TEST content


def hooks_test_rows():
    """H90-H93, matching CONTEXT.md §2.4's test set, appended under a new
    SALES section row, with a new trailing Signal column."""
    rows = [
        ['', 'SALES'],
        ['H90', 'TEST · Direct', 'leasing calls', 'Sales', 'Live',
         'None, fits everyone', 'L4, L3, L2, L1', '', 'Be direct about what we do.',
         'This is a cold email.', '', '', '', 'none'],
        ['H91', 'TEST · Slow listing', 'leasing calls', 'Sales', 'Live',
         'Signal listing', 'L4, L3, L2', 'listing_days: 30-69', 'Name the listing.',
         'Your listing has been up a while.', '', '', '', 'listing'],
        ['H92', 'TEST · Hiring leasing agents', 'leasing calls', 'Sales', 'Idea',
         'Signal hiring', 'L4, L3, L2', 'posted_within_days: 30; title_has: leasing agent, leasing consultant',
         'Name the open role.', 'You have a leasing agent role open.', '', '', '', 'hiring'],
        ['H93', 'TEST · Who I am', 'leasing calls', 'Sales', 'Idea',
         'None, fits everyone', 'L4, L3, L2, L1', '', 'Who I am and why I am writing.',
         'I run a small property management company.', '', '', '', 'none'],
    ]
    return rows


def magnets_test_rows():
    return [
        ['', 'SALES'],
        ['90', 'TEST · Walkthrough link', 'Live', 'Nothing, the link already exists',
         'I can send you a quick demo walkthrough for {{company}}. Just say yes and I will send it.',
         'Following up, want the demo walkthrough for {{company}}?',
         'Last note, want the walkthrough link?',
         'Names [asset 90]. Offer call times from the deliver by date on.',
         'L4, L3, L2, L1', 'L4, L3, L2, L1'],
        ['91', 'TEST · Custom after-hours check', 'Live',
         'A custom after-hours check, delivered as a link within 5 days',
         'I can run a custom after-hours check for {{company}} and send you a link within 5 days.',
         'Following up on the after-hours check for {{company}}, still want it?',
         'Last note on the after-hours check, want it?',
         'Names [asset 90]. Delivered as a link within 5 days. Offer call times from the deliver by date on.',
         'L4, L3, L2, L1', 'L4, L3, L2, L1'],
    ]


def assets_test_rows():
    return [
        ['', 'SALES'],
        ['90', 'TEST · Demo walkthrough', 'A link to the demo walkthrough page.',
         'After a yes on magnet 90 or 91', 'Sales TEST leads', 'Live', '', '',
         '', 'https://naironai.com/demo'],
    ]


def matrix_test_additions(header_row, sections_row):
    """New header cells for magnet columns 90/91, a new matrix-sections
    cell above them, and the 4 new TEST hook rows under a new section
    row, ticked TRUE against both new magnet columns."""
    old_width = len(header_row)
    header_row = header_row + ['90 · TEST · Walkthrough link', '91 · TEST · Custom after-hours check']
    sections_row = sections_row + ['SALES', '']
    old_tick_count = old_width - 2  # columns after '#' and 'Hook'
    new_rows = [['', 'SALES']]
    for hid, name in (
        ('H90', 'TEST · Direct'),
        ('H91', 'TEST · Slow listing'),
        ('H92', 'TEST · Hiring leasing agents'),
        ('H93', 'TEST · Who I am'),
    ):
        new_rows.append([hid, name] + ['FALSE'] * old_tick_count + ['TRUE', 'TRUE'])
    return header_row, sections_row, new_rows


def build_full_test_after(live: dict) -> dict:
    """`live`, with every tab's TEST content appended exactly once (the
    Step-1 build write, all TEST rows Live or Idea as spec'd)."""
    after = copy.deepcopy(live)

    hooks = after['Hooks']
    hb = sc.find_header_idx(hooks)
    hooks[hb] = hooks[hb] + ['Signal']
    after['Hooks'] = hooks + hooks_test_rows()

    magnets = after['Lead magnets']
    after['Lead magnets'] = magnets + magnets_test_rows()

    assets = after['Follow-up assets']
    ab = sc.find_header_idx(assets)
    assets[ab] = assets[ab] + ['Link']
    after['Follow-up assets'] = assets + assets_test_rows()

    matrix = after[sc.MATRIX_TAB]
    new_header, new_sections, new_rows = matrix_test_additions(matrix[1], matrix[0])
    matrix[0] = new_sections
    matrix[1] = new_header
    after[sc.MATRIX_TAB] = matrix + new_rows

    return after


# ------------------------------------------------------------------ tests


def test_identical_dirs_zero_changed():
    live = load_live()
    lines, code = run_compare(live, live)
    check('identical dirs: changed count', first_line(lines), "Luka's cells changed: 0 · new TEST rows: 0 · new section rows: 0 · new header cells: 0 () · new matrix cells: 0")
    check('identical dirs: exit code', code, 0)
    check('identical dirs: last line', lines[-1], "PASS: Luka's cells unchanged")


def test_full_test_content_zero_luka_changes():
    live = load_live()
    after = build_full_test_after(live)
    lines, code = run_compare(live, after)
    check('full TEST content: exit code', code, 0)
    check_true(
        'full TEST content: 0 Luka cells changed',
        first_line(lines).startswith("Luka's cells changed: 0 "),
        first_line(lines),
    )
    check_true(
        'full TEST content: new header cells 2 (Signal, Link)',
        'new header cells: 2 (Signal, Link)' in first_line(lines),
        first_line(lines),
    )
    check('full TEST content: last line is PASS', lines[-1], "PASS: Luka's cells unchanged")
    # every TEST id actually landed (sanity on the fixture builder itself)
    for tag in ('H90', 'H91', 'H92', 'H93'):
        check_true(f'full TEST content: {tag} row present', any(f'{sc.MATRIX_TAB} · {tag} ·' in ln or f'Hooks · {tag} ·' in ln for ln in lines), tag)


def test_luka_row_moved_unchanged_zero_changed():
    live = load_live()
    after = copy.deepcopy(live)
    hooks = after['Hooks']
    hb = sc.find_header_idx(hooks)
    # row hb+1 is the SALES section row; H1 is hb+2, so H2/H3 are hb+3/hb+4
    i2, i3 = hb + 3, hb + 4
    check_true('fixture sanity: H2 at expected row', hooks[i2][0] == 'H2', hooks[i2])
    check_true('fixture sanity: H3 at expected row', hooks[i3][0] == 'H3', hooks[i3])
    hooks[i2], hooks[i3] = hooks[i3], hooks[i2]
    after['Hooks'] = hooks
    lines, code = run_compare(live, after)
    check('moved row: changed count', first_line(lines), "Luka's cells changed: 0 · new TEST rows: 0 · new section rows: 0 · new header cells: 0 () · new matrix cells: 0")
    check('moved row: exit code', code, 0)


def test_editing_one_cell_of_h1_is_one_luka_change():
    live = load_live()
    after = copy.deepcopy(live)
    hooks = after['Hooks']
    hb = sc.find_header_idx(hooks)
    h1 = hooks[hb + 2]  # hb+1 is the SALES section row
    check_true('fixture sanity: row is H1', h1[0] == 'H1', h1)
    h1[9] = 'A different example line entirely.'  # the 'Example' column
    lines, code = run_compare(live, after)
    check('edit H1 cell: changed count', first_line(lines).split(' · ')[0], "Luka's cells changed: 1")
    check('edit H1 cell: exit code', code, 1)
    check('edit H1 cell: last line', lines[-1], "FAIL: 1 of Luka's cells changed")
    check_true(
        'edit H1 cell: detail line names H1 and class LUKA',
        any(ln.startswith('Hooks · H1 ·') and ln.endswith('· LUKA') for ln in lines[1:-1]),
        lines,
    )


def test_nonempty_signal_on_h1_is_luka():
    live = load_live()
    after = copy.deepcopy(live)
    hooks = after['Hooks']
    hb = sc.find_header_idx(hooks)
    hooks[hb] = hooks[hb] + ['Signal']  # the new column, allowed on its own
    h1 = hooks[hb + 2]  # hb+1 is the SALES section row
    check_true('fixture sanity: row is H1', h1[0] == 'H1', h1)
    while len(h1) < len(hooks[hb]) - 1:  # pad out to just before the new column
        h1.append('')
    h1.append('none')  # Luka's row filling a cell in the new column
    lines, code = run_compare(live, after)
    check('Signal on H1: changed count', first_line(lines).split(' · ')[0], "Luka's cells changed: 1")
    check('Signal on H1: exit code', code, 1)
    check_true(
        'Signal on H1: detail line names H1, signal, class LUKA',
        any(ln.startswith('Hooks · H1 · signal ·') and ln.endswith('· LUKA') for ln in lines[1:-1]),
        lines,
    )


def test_tick_change_in_luka_matrix_cell_is_luka():
    live = load_live()
    after = copy.deepcopy(live)
    matrix = after[sc.MATRIX_TAB]
    h1_row = matrix[3]
    check_true('fixture sanity: matrix row is H1', h1_row[0] == 'H1', h1_row)
    check_true('fixture sanity: H1 tick for magnet 24 is TRUE', h1_row[9] == 'TRUE', h1_row)
    h1_row[2] = 'TRUE'  # flip magnet 10's tick, previously FALSE
    lines, code = run_compare(live, after)
    check('tick change: changed count', first_line(lines).split(' · ')[0], "Luka's cells changed: 1")
    check('tick change: exit code', code, 1)
    check_true(
        'tick change: detail line names H1, magnet 10, class LUKA',
        any(ln.startswith(f'{sc.MATRIX_TAB} · H1 · 10 ·') and ln.endswith('· LUKA') for ln in lines[1:-1]),
        lines,
    )


def test_deleting_a_luka_row_is_luka():
    live = load_live()
    after = copy.deepcopy(live)
    hooks = after['Hooks']
    hb = sc.find_header_idx(hooks)
    h2_row = hooks[hb + 3]  # hb+1 SALES section, hb+2 H1, hb+3 H2
    check_true('fixture sanity: row is H2', h2_row[0] == 'H2', h2_row)
    nonempty_cells = sum(1 for c in h2_row if str(c).strip() != '')
    del hooks[hb + 3]
    after['Hooks'] = hooks
    lines, code = run_compare(live, after)
    check('delete H2: changed count', first_line(lines).split(' · ')[0], f"Luka's cells changed: {nonempty_cells - 1}")
    check('delete H2: exit code', code, 1)
    check_true(
        'delete H2: every detail line is class LUKA',
        all(ln.endswith('· LUKA') for ln in lines[1:-1]),
        lines,
    )
    check_true(
        'delete H2: at least one line names H2',
        any(ln.startswith('Hooks · H2 ·') for ln in lines[1:-1]),
        lines,
    )


def test_test_numbered_row_without_prefix_is_error():
    live = load_live()
    after = copy.deepcopy(live)
    hooks = after['Hooks']
    hooks.append(['H90', 'Oops no prefix', '', 'Sales', 'Live', 'None, fits everyone',
                  'L4, L3, L2, L1', '', 'x', 'x', '', '', ''])
    after['Hooks'] = hooks
    lines, code = run_compare(live, after)
    check('bad TEST name: exit code', code, 1)
    check('bad TEST name: line count', len(lines), 1)
    check_true('bad TEST name: error names the row', lines[0].startswith('ERROR:') and 'H90' in lines[0], lines[0])


def test_unheaded_column_write_on_luka_row_is_caught():
    """F2.7 contract bug repro: a value written into a column that has no
    header in either snapshot (an off-by-one on an appended header, say,
    where Signal lands one column later than its header) must still be
    caught as a Luka-row violation — never silently invisible just
    because header_columns() has nothing to key it by."""
    live = load_live()
    after = copy.deepcopy(live)
    hooks = after['Hooks']
    hb = sc.find_header_idx(hooks)
    h1 = hooks[hb + 2]
    check_true('fixture sanity: row is H1', h1[0] == 'H1', h1)
    while len(h1) < 14:
        h1.append('')
    h1[13] = 'none'  # column N: no header there in before or after
    after['Hooks'] = hooks

    matrix = after[sc.MATRIX_TAB]
    h1row = matrix[3]
    check_true('fixture sanity: matrix row is H1', h1row[0] == 'H1', h1row)
    while len(h1row) < 15:
        h1row.append('')
    h1row[14] = 'TRUE'  # column O: no magnet header there either
    after[sc.MATRIX_TAB] = matrix

    lines, code = run_compare(live, after)
    check('unheaded column write: changed count', first_line(lines).split(' · ')[0], "Luka's cells changed: 2")
    check('unheaded column write: exit code', code, 1)
    check_true(
        'unheaded column write: Hooks col13 flagged LUKA',
        any(ln.startswith('Hooks · H1 · col13 ·') and ln.endswith('· LUKA') for ln in lines[1:-1]),
        lines,
    )
    check_true(
        'unheaded column write: matrix col14 flagged LUKA',
        any(ln.startswith(f'{sc.MATRIX_TAB} · H1 · col14 ·') and ln.endswith('· LUKA') for ln in lines[1:-1]),
        lines,
    )


def test_unheaded_column_write_on_test_row_is_allowed():
    """The same unheaded-column write, but on a TEST row / under a TEST
    matrix column, must stay allowed (0 Luka cells changed) — the new
    positional diffing must not turn every TEST row into a false
    positive."""
    live = load_live()
    after = build_full_test_after(live)

    hooks = after['Hooks']
    h90 = next(r for r in hooks if r and r[0] == 'H90')
    while len(h90) < 20:
        h90.append('')
    h90[19] = 'whatever'  # an unheaded column, well past the real header

    lines, code = run_compare(live, after)
    check('unheaded column on TEST row: exit code', code, 0)
    check_true(
        'unheaded column on TEST row: 0 Luka cells changed',
        first_line(lines).startswith("Luka's cells changed: 0 "),
        first_line(lines),
    )
    check('unheaded column on TEST row: last line is PASS', lines[-1], "PASS: Luka's cells unchanged")


def test_new_section_row_with_extra_cell_is_luka():
    """M5 guard, now locked in by a test: a brand new section row is only
    allowed to carry its column A (blank) and column B (the label) — any
    other nonempty cell on that same new row is a Luka-cell violation,
    not a free pass just because the row itself is new."""
    live = load_live()
    after = copy.deepcopy(live)
    hooks = after['Hooks']
    after['Hooks'] = hooks + [['', 'SALES', '', '', '', '', '', '', '', 'unexpected']]
    lines, code = run_compare(live, after)
    check('new section row extra cell: exit code', code, 1)
    check_true(
        'new section row extra cell: changed count is 1',
        first_line(lines).startswith("Luka's cells changed: 1 "),
        first_line(lines),
    )
    check_true(
        'new section row extra cell: the extra cell is LUKA',
        any("'unexpected'" in ln and ln.endswith('· LUKA') for ln in lines[1:-1]),
        lines,
    )
    check_true(
        'new section row extra cell: the label cell (SALES) is still allowed',
        any("'' -> 'SALES'" in ln and ln.endswith('· new section row') for ln in lines[1:-1]),
        lines,
    )


def test_pre_header_row_edit_is_caught():
    """M7 guard, now locked in by a test: a cell in a row ABOVE the header
    (keyed `pre:<i>`, diffed positionally since there's no header yet to
    key it by name) is still compared — removing that pass entirely would
    let a change above the header through silently."""
    live = load_live()
    before = copy.deepcopy(live)
    hooks = before['Hooks']
    hooks.insert(0, ['', 'guidance: do not edit this sheet directly'])
    before['Hooks'] = hooks
    after = copy.deepcopy(before)
    after['Hooks'][0] = ['', 'guidance: EDITED']

    lines, code = run_compare(before, after)
    check('pre-header edit: changed count', first_line(lines), "Luka's cells changed: 1 · new TEST rows: 0 · new section rows: 0 · new header cells: 0 () · new matrix cells: 0")
    check('pre-header edit: exit code', code, 1)
    check_true(
        'pre-header edit: detail line names pre:0, class LUKA',
        any(ln.startswith('Hooks · pre:0 · col1 ·') and ln.endswith('· LUKA') for ln in lines[1:-1]),
        lines,
    )


def test_norm_header_drops_parens_and_collapses_separators():
    # the whole parenthetical drops, interior words included
    check('norm_header: drops a trailing paren group entirely',
          sc.norm_header('  Subject (set later)  '), 'subject')
    check('norm_header: drops every paren group, not only a trailing one',
          sc.norm_header('Criteria (set later) notes (internal)'), 'criteria notes')
    # with no parens, underscores/hyphens/spaces all collapse the same way
    check('norm_header: underscore and hyphen collapse like a space',
          sc.norm_header('Subject_Per-Hook'), 'subject per hook')
    check('norm_header: an underscore spelling matches a spaced one',
          sc.norm_header('Employee_range'), sc.norm_header('employee range'))


def test_duplicate_header_is_error():
    live = load_live()
    after = copy.deepcopy(live)
    hooks = after['Hooks']
    hb = sc.find_header_idx(hooks)
    hooks[hb] = hooks[hb] + ['Example']  # 'Example' already exists in this header
    after['Hooks'] = hooks
    lines, code = run_compare(live, after)
    check('duplicate header: exit code', code, 2)
    check('duplicate header: line count', len(lines), 1)
    check_true(
        'duplicate header: error names the tab and the repeated header',
        lines[0].startswith('ERROR:') and 'Hooks' in lines[0] and 'Example' in lines[0],
        lines[0],
    )


def test_magnet_m_rename_zero_luka_changes():
    """Luka renamed the sheet's TEST magnet ids 90/91 to M90/M91 and added
    two more, M92/M93 (2026-10-28, CONTEXT.md decisions). An old snapshot
    keyed 90/91 and a new one keyed M90/M91/M92/M93 — same TEST rows, same
    TEST matrix columns and headers, just renamed/grown — must still
    report 0 Luka cells changed: a TEST id's rename is a TEST-row/column
    change, never a Luka-cell change."""
    live = load_live()
    before = build_full_test_after(live)  # magnets 90/91, matrix cols '90 · ...' / '91 · ...'

    after = copy.deepcopy(before)
    magnets = after['Lead magnets']
    for row in magnets:
        if row and row[0] == '90':
            row[0] = 'M90'
        elif row and row[0] == '91':
            row[0] = 'M91'
    magnets.append(['M92', 'TEST · Direct Pitch + Video', 'Live', 'A short AI pitch video',
                     'I made a short video pitch for {{company}}. Want me to send it?',
                     'Following up, want the pitch video for {{company}}?',
                     'Last note, want the pitch video?',
                     'Names [asset 90]. Offer call times from the deliver by date on.',
                     'L4, L3, L2, L1', 'L4, L3, L2, L1'])
    magnets.append(['M93', 'TEST · Direct Question + Video', 'Live', 'A short AI question video',
                     'I made a short video on a question for {{company}}. Want me to send it?',
                     'Following up, still want the question video for {{company}}?',
                     'Last note, want the question video?',
                     'Names [asset 90]. Offer call times from the deliver by date on.',
                     'L4, L3, L2, L1', 'L4, L3, L2, L1'])
    after['Lead magnets'] = magnets

    matrix = after[sc.MATRIX_TAB]
    old_90 = f'90 {sc.MIDDOT} TEST {sc.MIDDOT} Walkthrough link'
    old_91 = f'91 {sc.MIDDOT} TEST {sc.MIDDOT} Custom after-hours check'
    header = [
        f'M90 {sc.MIDDOT} TEST {sc.MIDDOT} Walkthrough link' if c == old_90 else
        f'M91 {sc.MIDDOT} TEST {sc.MIDDOT} Custom after-hours check' if c == old_91 else c
        for c in matrix[1]
    ]
    header = header + [f'M92 {sc.MIDDOT} TEST {sc.MIDDOT} Direct Pitch + Video',
                        f'M93 {sc.MIDDOT} TEST {sc.MIDDOT} Direct Question + Video']
    check_true('fixture sanity: 90/91 headers found to rename', old_90 in matrix[1] and old_91 in matrix[1], matrix[1])
    matrix[1] = header
    matrix[0] = matrix[0] + ['', '']  # M92/M93 sit under the same TEST SALES label, no new section cell needed
    after[sc.MATRIX_TAB] = matrix

    lines, code = run_compare(before, after)
    check('magnet M-rename: exit code', code, 0)
    check_true(
        'magnet M-rename: 0 Luka cells changed',
        first_line(lines).startswith("Luka's cells changed: 0 "),
        first_line(lines),
    )
    check('magnet M-rename: last line is PASS', lines[-1], "PASS: Luka's cells unchanged")


def test_luka_magnet_row_edit_is_still_luka():
    """Regression guard for the M-prefix widening: Luka's own numbered
    magnet rows (1-24) must still classify as his, not get swept up by
    the widened 'Lead magnets' id pattern."""
    live = load_live()
    after = copy.deepcopy(live)
    magnets = after['Lead magnets']
    row7 = next(r for r in magnets if r and r[0] == '7')
    check_true('fixture sanity: row is magnet 7', row7[0] == '7', row7)
    row7[3] = 'A different thing they get entirely.'  # 'What they get' column
    lines, code = run_compare(live, after)
    check('edit magnet 7: changed count', first_line(lines).split(f' {sc.MIDDOT} ')[0], "Luka's cells changed: 1")
    check('edit magnet 7: exit code', code, 1)
    check_true(
        'edit magnet 7: detail line names magnet 7, class LUKA',
        any(ln.startswith(f'Lead magnets {sc.MIDDOT} 7 {sc.MIDDOT}') and ln.endswith(f'{sc.MIDDOT} LUKA') for ln in lines[1:-1]),
        lines,
    )


def test_missing_tab_file_is_error():
    live = load_live()
    before_dir = write_dir(live)
    after_dir = write_dir(live)
    os.remove(os.path.join(after_dir, f'{sc.MATRIX_TAB}.json'))
    lines, code = sc.run(before_dir, after_dir)
    check('missing file: exit code', code, 2)
    check('missing file: line count', len(lines), 1)
    check_true('missing file: error names the missing file', lines[0].startswith('ERROR: missing file:'), lines[0])


TESTS = (
    test_identical_dirs_zero_changed,
    test_full_test_content_zero_luka_changes,
    test_luka_row_moved_unchanged_zero_changed,
    test_editing_one_cell_of_h1_is_one_luka_change,
    test_nonempty_signal_on_h1_is_luka,
    test_tick_change_in_luka_matrix_cell_is_luka,
    test_deleting_a_luka_row_is_luka,
    test_unheaded_column_write_on_luka_row_is_caught,
    test_unheaded_column_write_on_test_row_is_allowed,
    test_new_section_row_with_extra_cell_is_luka,
    test_pre_header_row_edit_is_caught,
    test_norm_header_drops_parens_and_collapses_separators,
    test_duplicate_header_is_error,
    test_test_numbered_row_without_prefix_is_error,
    test_magnet_m_rename_zero_luka_changes,
    test_luka_magnet_row_edit_is_still_luka,
    test_missing_tab_file_is_error,
)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as e:  # one broken test never hides the rest
            FAILURES.append(f"{fn.__name__} raised {type(e).__name__}: {e}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print('all sheet_compare tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
