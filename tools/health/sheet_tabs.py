"""Dashboard tabs in the Outreach Planner sheet, built from sheet data only.

WHY (Luka, 2026-10-15): one card-style "Prospecting" tab he can read at a
glance instead of asking for numbers. His rule: built ONLY from sheet data,
no cloud job and no vendor query behind it. Every number on the tab is a
formula over the hidden "Daily" tab, which
context/process/workflows/batch/batch_log.py rewrites after every batch step
on both batch systems (Contract 2 in the build spec), so the tab is as fresh
as the last batch. The layout is the approved mock ("Prospecting (mock)",
sheetId 910001): slate palette, 4px status stripe, label + pill row, big
number, two comparison rows, a sparkline on the right spanning big..cmp2,
thin border drawn last, gridlines hidden.

Daily columns are always found by their header name (MATCH on Daily!1:1),
never by letter, so batch_log may add or move Daily columns freely. The
date range, the previous period and every intermediate number live in hidden
helper cells (columns M:N of this tab, name then value); the status colours
(stripe, pill, good/bad deltas) are conditional-format rules over those
helper cells, so they follow the numbers.

    python3 -m tools.health.sheet_tabs prospecting                 # dry run: request count + summary
    python3 -m tools.health.sheet_tabs prospecting --dump PATH     # also writes the request list as JSON
    python3 -m tools.health.sheet_tabs prospecting --apply         # (re)creates the tab

Dry by default. --apply sends ONE `~/bin/gsheets batch` call
(spreadsheets.batchUpdate as crm@): delete the Prospecting tab if present,
add it back as the first tab (index 0), fill it, hide Daily, set the
spreadsheet time zone to Europe/London (so TODAY() matches the Batches and
Daily dates). One call is atomic: a rejected request leaves the sheet as it
was. No request writes another tab's cells. --apply refuses while the Daily
tab or one of its headers is missing (run batch_log sync --apply first).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date

from tools.planner import sheet as sh

SHEET_ID = sh.DEFAULT_SHEET_ID
TAB, TAB_ID = 'Prospecting', 920001          # fixed id: #gid links to the tab survive a rebuild
DAILY = 'Daily'
TIME_ZONE = 'Europe/London'
# Money and Deliverability point at the approved mock tabs until those tabs are built.
NAV = [('Prospecting', TAB_ID), ('Money', 910002), ('Deliverability', 910003)]

# Contract 2: the Daily headers this tab reads (key -> exact header text).
# 'Never picked 51-250' / 'Never picked 11-50' exist in Daily but no card uses them.
DAILY_HEADERS = {
    'date': 'Date',
    'contacted': 'People contacted',
    'emails': 'Emails sent',
    'used': 'Accounts used',
    'selected': 'Accounts selected',
    'found': 'People found',
    'searched_contacted': 'Contacted at searched accounts',
    'reached': 'Accounts reached to date',
    'in_icp': 'In-ICP accounts',
    'never': 'Accounts never picked',
    'conversations': 'New conversations',
}
SYNCED = 'Synced'                            # Daily!O1, its value (sync time text) under it

GOAL, GOAL_START, GOAL_END = 100, date(2026, 10, 7), date(2026, 12, 31)
GOAL_DAYS = (GOAL_END - GOAL_START).days     # 85
TARGET_RATE = 0.22                           # conversations per 100 emails Luka intends
PRESETS = ('Last 7 days', 'Last 14 days', 'Last 30 days', 'This month', 'Last month', 'All time', 'Custom')
MINUS = '\u2212'                             # signed deltas use the real minus sign (U+2212)


# ------------------------------------------------------------------- layout engine (from the approved mock)

def rgb(h):
    h = h.lstrip('#')
    return {'red': int(h[0:2], 16) / 255, 'green': int(h[2:4], 16) / 255, 'blue': int(h[4:6], 16) / 255}


CARD, WHITE, EDGE = rgb('#F8FAFC'), rgb('#FFFFFF'), rgb('#E2E8F0')
INK, SUB, MUTED = rgb('#0F172A'), rgb('#475569'), rgb('#64748B')
STATUS = {'red': '#B91C1C', 'amber': '#B45309', 'green': '#15803D', 'gray': '#CBD5E1'}
BAR, BAR_LAST, LINE = '#CBD5E1', '#334155', '#475569'
FONT = 'Roboto'

COLS = [24, 4, 165, 135, 200, 28, 4, 165, 135, 200, 24]   # A margin, B stripe, C-E card, F gutter, G stripe, H-J card, K
LEFT, RIGHT = 1, 6                                          # stripe column of each card
CARD_ROWS = [12, 24, 62, 24, 24, 14]                        # pad, label, big, cmp1, cmp2, pad; chart = right column, big..cmp2
TOP = 6                                                     # first card row (0-based)
HEADER_ROWS = [16, 44, 22, 18, 28, 22]
VISIBLE_COLS = 12                                           # A..L are the page; helpers sit to the right
NAME_COL, VALUE_COL = 12, 13                                # M: helper name, N: helper value (both hidden)
GRID_COLS = VALUE_COL + 1

# The date selector (0-based row 4 = sheet row 5): preset C5, custom From D5, custom To E5.
SEL_ROW = 4
PRESET_CELL, FROM_CELL, TO_CELL = '$C$5', '$D$5', '$E$5'

INT = {'type': 'NUMBER', 'pattern': '#,##0'}
PCT = {'type': 'PERCENT', 'pattern': '0%'}
RATE = {'type': 'NUMBER', 'pattern': '0.0#'}
ONE_DP = {'type': 'NUMBER', 'pattern': '0.0'}
TWO_DP = {'type': 'NUMBER', 'pattern': '0.00'}
DAY = {'type': 'DATE', 'pattern': 'd mmm yyyy'}


def fmt(fg=INK, size=11, bold=False, bg=CARD, h='LEFT', v='MIDDLE', nf=None):
    f = {'backgroundColor': bg, 'horizontalAlignment': h, 'verticalAlignment': v, 'wrapStrategy': 'CLIP',
         'textFormat': {'foregroundColor': fg, 'fontFamily': FONT, 'fontSize': size, 'bold': bold}}
    if nf:
        f['numberFormat'] = nf
    return f


def cell(sheet, r, c, value=None, f=None):
    ev = None
    if isinstance(value, str) and value.startswith('='):
        ev = {'formulaValue': value}
    elif value is not None:
        ev = {'stringValue': str(value)}
    data = {'userEnteredFormat': f or fmt()}
    if ev:
        data['userEnteredValue'] = ev
    return {'updateCells': {'start': {'sheetId': sheet, 'rowIndex': r, 'columnIndex': c},
                            'rows': [{'values': [data]}], 'fields': 'userEnteredValue,userEnteredFormat'}}


def grid(sheet, r0, r1, c0, c1):
    return {'sheetId': sheet, 'startRowIndex': r0, 'endRowIndex': r1, 'startColumnIndex': c0, 'endColumnIndex': c1}


def merge(sheet, r0, r1, c0, c1):
    return {'mergeCells': {'range': grid(sheet, r0, r1, c0, c1), 'mergeType': 'MERGE_ALL'}}


def fill(sheet, r0, r1, c0, c1, color):
    return {'repeatCell': {'range': grid(sheet, r0, r1, c0, c1),
                           'cell': {'userEnteredFormat': {'backgroundColor': color}},
                           'fields': 'userEnteredFormat.backgroundColor'}}


def paint(sheet, r0, r1, c0, c1, ref, kind):
    """Conditional-format rules colouring a range by a helper cell holding
    'red' / 'amber' / 'green' (anything else keeps the base format).
    kind 'bg' = the stripe's fill, 'fg' = bold coloured text."""
    out = []
    for tone in ('red', 'amber', 'green'):
        style = ({'backgroundColor': rgb(STATUS[tone])} if kind == 'bg'
                 else {'textFormat': {'foregroundColor': rgb(STATUS[tone]), 'bold': True}})
        out.append({'addConditionalFormatRule': {'rule': {
            'ranges': [grid(sheet, r0, r1, c0, c1)],
            'booleanRule': {'condition': {'type': 'CUSTOM_FORMULA',
                                          'values': [{'userEnteredValue': f'={ref}="{tone}"'}]},
                            'format': style}}}})
    return out


def card(sheet, row, stripe, c):
    """c: label, status (helper ref), pill, big, big_nf, rows [(label, value, tone ref|None, nf|None)] x2,
    chart (formula). Returns (cell requests, conditional-format rules)."""
    s, c1, c2, c3 = stripe, stripe + 1, stripe + 2, stripe + 3
    r = [row + i for i in range(len(CARD_ROWS))]
    edge = {'style': 'SOLID', 'color': EDGE}
    out = [fill(sheet, r[0], r[-1] + 1, c1, c3 + 1, CARD),
           fill(sheet, r[0], r[-1] + 1, s, s + 1, rgb(STATUS['gray']))]
    rules = paint(sheet, r[0], r[-1] + 1, s, s + 1, c['status'], 'bg')
    out += [cell(sheet, r[1], c1, c['label'], fmt(MUTED, 9, True)), merge(sheet, r[1], r[1] + 1, c1, c3)]
    out += [cell(sheet, r[1], c3, c.get('pill') or None, fmt(MUTED, 9, True, h='RIGHT'))]
    rules += paint(sheet, r[1], r[1] + 1, c3, c3 + 1, c['status'], 'fg')
    out += [cell(sheet, r[2], c1, c['big'], fmt(INK, 36, True, nf=c.get('big_nf'))),
            merge(sheet, r[2], r[2] + 1, c1, c3)]
    for i, (lab, val, tone, nf) in enumerate(c['rows'][:2]):
        out += [cell(sheet, r[3 + i], c1, lab, fmt(SUB, 10)), cell(sheet, r[3 + i], c2, val, fmt(INK, 10, nf=nf))]
        if tone:
            rules += paint(sheet, r[3 + i], r[3 + i] + 1, c2, c2 + 1, tone, 'fg')
    out += [cell(sheet, r[2], c3, c['chart'], fmt(MUTED, 10, h='CENTER')), merge(sheet, r[2], r[4] + 1, c3, c3 + 1)]
    # border last: a later cell write would wipe it
    out.append({'updateBorders': {'range': grid(sheet, r[0], r[-1] + 1, s, c3 + 1),
                                  'top': edge, 'bottom': edge, 'left': edge, 'right': edge}})
    return out, rules


def header(sheet, title, subtitle):
    out = [cell(sheet, 1, 2, title, fmt(INK, 24, True, bg=WHITE)), merge(sheet, 1, 2, 2, 5)]
    for i, (name, gid) in enumerate(NAV):
        here = gid == sheet
        v = name if here else f'=HYPERLINK("#gid={gid}","{name} ›")'
        out.append(cell(sheet, 1, 7 + i, v, fmt(INK if here else SUB, 11, here, bg=WHITE,
                                                 h='RIGHT' if i == 2 else 'LEFT')))
    out += [cell(sheet, 2, 2, subtitle, fmt(MUTED, 11, bg=WHITE)), merge(sheet, 2, 3, 2, 5)]
    out += [cell(sheet, 3, 2, 'DATES', fmt(MUTED, 9, True, bg=WHITE, v='BOTTOM')),
            cell(sheet, 3, 3, 'FROM (CUSTOM)', fmt(MUTED, 9, True, bg=WHITE, v='BOTTOM')),
            cell(sheet, 3, 4, 'TO (CUSTOM)', fmt(MUTED, 9, True, bg=WHITE, v='BOTTOM')),
            cell(sheet, SEL_ROW, 2, PRESETS[0], fmt(INK, 11, True, bg=WHITE)),
            cell(sheet, SEL_ROW, 3, '=TODAY()-6', fmt(SUB, 11, bg=WHITE, nf=DAY)),
            cell(sheet, SEL_ROW, 4, '=TODAY()', fmt(SUB, 11, bg=WHITE, nf=DAY)),
            {'setDataValidation': {'range': grid(sheet, SEL_ROW, SEL_ROW + 1, 2, 3),
                                   'rule': {'condition': {'type': 'ONE_OF_LIST', 'values': [
                                       {'userEnteredValue': v} for v in PRESETS]},
                                       'showCustomUi': True, 'strict': True}}},
            {'setDataValidation': {'range': grid(sheet, SEL_ROW, SEL_ROW + 1, 3, 5),
                                   'rule': {'condition': {'type': 'DATE_IS_VALID'}, 'strict': True}}}]
    line = {'style': 'SOLID', 'color': EDGE}
    for c in (2, 3, 4):
        out.append({'updateBorders': {'range': grid(sheet, SEL_ROW, SEL_ROW + 1, c, c + 1),
                                      'top': line, 'bottom': line, 'left': line, 'right': line}})
    return out


def heights(n_card_rows):
    out = list(HEADER_ROWS)
    for _ in range(n_card_rows):
        out += CARD_ROWS + [18]
    return out


def layout(sheet, n_card_rows):
    out = []
    for i, w in enumerate(COLS):
        out.append({'updateDimensionProperties': {'range': {'sheetId': sheet, 'dimension': 'COLUMNS',
                                                            'startIndex': i, 'endIndex': i + 1},
                                                  'properties': {'pixelSize': w}, 'fields': 'pixelSize'}})
    hs = heights(n_card_rows)
    for i, h in enumerate(hs):
        out.append({'updateDimensionProperties': {'range': {'sheetId': sheet, 'dimension': 'ROWS',
                                                            'startIndex': i, 'endIndex': i + 1},
                                                  'properties': {'pixelSize': h}, 'fields': 'pixelSize'}})
    out.append(fill(sheet, 0, len(hs) + 10, 0, VISIBLE_COLS, WHITE))
    return out


# ------------------------------------------------------------------- formulas

def a1_col(index: int) -> str:
    return sh.col_letter(index + 1)


class Helpers:
    """Hidden cells the cards and the colour rules read: name in column M,
    formula in column N, one per row from the top. add() returns the value
    cell's absolute A1 ('$N$7'), which later formulas use."""

    def __init__(self) -> None:
        self.rows: list[tuple[str, str]] = []

    def add(self, name: str, formula: str) -> str:
        self.rows.append((name, '=' + formula))
        return f'${a1_col(VALUE_COL)}${len(self.rows)}'

    def requests(self, sheet) -> list[dict]:
        return [{'updateCells': {'start': {'sheetId': sheet, 'rowIndex': 0, 'columnIndex': NAME_COL},
                                 'rows': [{'values': [{'userEnteredValue': {'stringValue': n}},
                                                      {'userEnteredValue': {'formulaValue': f}}]}
                                          for n, f in self.rows],
                                 'fields': 'userEnteredValue'}}]


class Daily:
    """Column references into the Daily tab, each found by its header name.
    A column is OFFSET(Daily!$A$2, 0, <MATCH>-1, <sheet rows>-1, 1): row 2 to
    the tab's last row of the column whose row-1 header matches, so the
    header row never enters a sum or a chart and no reference runs past the
    tab's edge."""

    def __init__(self, h: Helpers) -> None:
        self.at_col = {k: h.add(f'Daily column: {name}', f'MATCH("{name}",{DAILY}!$1:$1,0)')
                       for k, name in DAILY_HEADERS.items()}

    def col(self, key: str) -> str:
        return f'OFFSET({DAILY}!$A$2,0,{self.at_col[key]}-1,ROWS({DAILY}!$A:$A)-1,1)'

    @property
    def dates(self) -> str:
        return self.col('date')

    def total(self, key, lo, hi) -> str:
        """Sum of a column over the days lo..hi (inclusive)."""
        d = self.dates
        return f'SUMIFS({self.col(key)},{d},">="&({lo}),{d},"<="&({hi}))'

    def upto(self, key, day) -> str:
        """Sum of a column over every day on or before `day`."""
        return f'SUMIFS({self.col(key)},{self.dates},"<="&({day}))'

    def value_at(self, key, day) -> str:
        """The column's value on the newest day on or before `day` that has one; '' when none does."""
        d, x = self.dates, self.col(key)
        newest = f'MAXIFS({d},{d},"<="&({day}),{x},"<>")'
        return f'IF(COUNTIFS({d},"<="&({day}),{x},"<>")=0,"",SUMIFS({x},{d},{newest}))'

    def running(self, key) -> str:
        """Running total down the column (Daily rows are in date order)."""
        return f'SCAN(0,{self.col(key)},LAMBDA(acc,x,acc+N(x)))'

    def within(self, lo, hi) -> str:
        """FILTER conditions for the days lo..hi."""
        return f'{self.dates}>={lo},{self.dates}<={hi}'


def signed(x, pattern='#,##0', dp=0) -> str:
    """'+93' / '−93' / '0' as text; the sign follows the value rounded to what is shown."""
    r = f'ROUND({x},{dp})'
    return f'IF({r}<0,"{MINUS}",IF({r}>0,"+",""))&TEXT(ABS({x}),"{pattern}")'


def spark_line(data) -> str:
    return (f'=IFERROR(SPARKLINE({data},{{"charttype","line";"color","{LINE}";"linewidth",1.5;"ymin",0}}),'
            f'"No data yet")')


def spark_columns(data) -> str:
    """Grey columns, latest bar dark, zero baseline."""
    return (f'=IFERROR(SPARKLINE({data},{{"charttype","column";"color","{BAR}";"lastcolor","{BAR_LAST}";'
            f'"empty","zero";"axis",true;"axiscolor","{BAR}";"ymin",0}}),"No data yet")')


def prospecting_cards(h: Helpers) -> tuple[list[dict], str]:
    """The six cards (2 per row) and the subtitle formula. Every helper is
    added to `h` in the order it is needed."""
    d = Daily(h)
    today = h.add('today', 'TODAY()')
    synced = h.add('Daily synced at', f'IFERROR(INDEX({DAILY}!$2:$2,MATCH("{SYNCED}",{DAILY}!$1:$1,0)),"")')
    subtitle = (f'="As of "&IF(ISNUMBER({synced}),TEXT({synced},"d mmm yyyy, hh:mm"),IF({synced}="","—",{synced}))'
                f'&" · updates after every batch"')

    # the date selector: effective From/To and the previous period of the same length
    preset = h.add('preset', PRESET_CELL)
    first = h.add('first Daily day', f'IF(COUNT({d.dates})=0,{today},MIN({d.dates}))')
    to_raw = h.add('to (as picked)', f'IF({preset}="Custom",IF(ISNUMBER({TO_CELL}),{TO_CELL},{today}),'
                                     f'IF({preset}="Last month",EOMONTH({today},-1),{today}))')
    from_raw = h.add('from (as picked)', f'IF({preset}="Custom",IF(ISNUMBER({FROM_CELL}),{FROM_CELL},{to_raw}-6),'
                                         f'SWITCH({preset},"Last 14 days",{today}-13,"Last 30 days",{today}-29,'
                                         f'"This month",EOMONTH({today},-1)+1,"Last month",EOMONTH({today},-2)+1,'
                                         f'"All time",{first},{today}-6))')
    lo = h.add('from', f'MIN({from_raw},{to_raw})')
    hi = h.add('to', f'MAX({from_raw},{to_raw})')
    n = h.add('days in range', f'{hi}-{lo}+1')
    plo = h.add('previous from', f'{lo}-{n}')
    phi = h.add('previous to', f'{lo}-1')
    vs_prev = f'="vs previous "&{n}&" days"'
    within = d.within(lo, hi)
    cards = []

    # 1. conversations against the 100-by-31-Dec goal
    # batch_log writes 0 on days the reply sheet was read and leaves the column blank when the read
    # failed: unknown must show "—" in grey, never a red 0 (review 2026-10-15)
    known = h.add('conversations known (Attio read)', f'COUNT({d.col("conversations")})>0')
    conv = h.add('conversations, all days', f'SUM({d.col("conversations")})')
    start = f'DATE({GOAL_START.year},{GOAL_START.month},{GOAL_START.day})'
    pace = h.add('pace today', f'ROUND({GOAL}*MIN(MAX({today}-{start},0),{GOAL_DAYS})/{GOAL_DAYS},1)')
    gap = h.add('conversations minus pace', f'{conv}-{pace}')
    conv_r = h.add('conversations in range', d.total('conversations', lo, hi))
    s1 = h.add('status: conversations', f'IF({known},IF({conv}<{pace},"red","green"),"gray")')
    t1a = h.add('tone: vs pace', f'IF({known},IF({gap}<0,"red","green"),"ink")')
    t1b = h.add('tone: conversations in range', f'IF({known},IF({conv_r}>0,"green","ink"),"ink")')
    conv_chart = spark_line(f'FILTER({d.running("conversations")},{within})')
    cards.append(dict(
        label=f'CONVERSATIONS · GOAL {GOAL} BY {GOAL_END.day} {GOAL_END.strftime("%b").upper()}',
        status=s1, pill=f'=IF({s1}="red","BEHIND PACE",IF({s1}="green","ON PACE",""))',
        big=f'=IF({known},{conv},"—")', big_nf=INT,
        rows=[(f'="vs pace today ("&TEXT({pace},"0.0")&")"', f'=IF({known},{signed(gap, "0.0", 1)},"—")', t1a, None),
              ('in your dates', f'=IF({known},{signed(conv_r)},"—")', t1b, None)],
        chart=f'=IF({known},{conv_chart[1:]},"No data yet")'))

    # 2. days of never-picked accounts left at the last 7 days' burn (ignores the date selector)
    never = h.add('never picked, newest', d.value_at('never', today))
    burn = h.add('accounts used per day, last 7 days', f'{d.total("used", f"{today}-6", today)}/7')
    left = h.add('days left', f'IF(OR({never}="",{burn}=0),"—",ROUND({never}/{burn}))')
    never_then = h.add('never picked, 7 days ago', d.value_at('never', f'{today}-7'))
    burn_then = h.add('accounts used per day, the 7 days before that',
                      f'{d.total("used", f"{today}-13", f"{today}-7")}/7')
    left_then = h.add('days left, 7 days ago', f'IF(OR({never_then}="",{burn_then}=0),"—",ROUND({never_then}/{burn_then}))')
    left_delta = h.add('days left minus 7 days ago', f'IF(OR({left}="—",{left_then}="—"),"",{left}-{left_then})')
    s2 = h.add('status: days left', f'IF({never}="","gray",IF({left}="—","green",'
                                    f'IF({left}<7,"red",IF({left}<21,"amber","green"))))')
    t2a = h.add('tone: days left vs 7 days ago', f'IF({left_delta}="","ink",IF({left_delta}<0,"red",'
                                                 f'IF({left_delta}>0,"green","ink")))')
    cards.append(dict(
        label='DAYS OF ACCOUNTS LEFT', status=s2, pill=f'=IF({s2}="red","ACT NOW",IF({s2}="amber","WATCH",""))',
        big=f'={left}', big_nf=INT,
        rows=[('vs 7 days ago', f'=IF({left_delta}="","—",{signed(left_delta)}&" days")', t2a, None),
              ('accounts used per day', f'="≈"&TEXT(ROUND({burn}),"#,##0")', None, None)],
        chart=spark_line(f'FILTER({d.col("never")},{within},{d.col("never")}<>"")')))

    # 3. people contacted in the picked dates vs the previous period of the same length
    pc = h.add('people contacted in range', d.total('contacted', lo, hi))
    pc_prev = h.add('people contacted, previous period', d.total('contacted', plo, phi))
    pc_delta = h.add('people contacted minus previous', f'{pc}-{pc_prev}')
    pc_pct = h.add('people contacted change %', f'IF({pc_prev}=0,"",{pc_delta}/{pc_prev})')
    sc = h.add('contacted at searched accounts in range', d.total('searched_contacted', lo, hi))
    sel = h.add('accounts selected in range', d.total('selected', lo, hi))
    per = h.add('contacted per selected account', f'IF({sel}=0,"—",{sc}/{sel})')
    s3 = h.add('status: people contacted', f'IF({pc_pct}="","green",IF({pc_pct}<-0.25,"amber","green"))')
    t3a = h.add('tone: people contacted vs previous', f'IF({pc_delta}<0,"red","green")')
    cards.append(dict(
        label='PEOPLE CONTACTED · YOUR DATES', status=s3, pill='', big=f'={pc}', big_nf=INT,
        rows=[(vs_prev, f'=IF({pc_pct}="",{signed(pc_delta)},'
                        f'{signed(pc_pct, "0%", 2)}&" ("&{signed(pc_delta)}&")")', t3a, None),
              ('per account', f'={per}', None, ONE_DP)],
        chart=spark_columns(f'FILTER({d.col("contacted")},{within})')))

    # 4. accounts reached as a share of In-ICP (ignores the date selector)
    reached = h.add('accounts reached, newest', d.value_at('reached', today))
    icp = h.add('In-ICP accounts, newest', d.value_at('in_icp', today))
    reach = h.add('reached % of In-ICP', f'IF(N({icp})=0,"—",N({reached})/{icp})')
    reached_then = h.add('accounts reached, 7 days ago', d.value_at('reached', f'{today}-7'))
    reach_pts = h.add('reached % minus 7 days ago (pts)',
                      f'IF(OR({reach}="—",{reached_then}=""),"",ROUND(100*({reach}-{reached_then}/{icp})))')
    s4 = h.add('status: accounts reached', f'IF({reach}="—","gray","green")')
    t4a = h.add('tone: reached vs 7 days ago', f'IF({reach_pts}="","ink",IF({reach_pts}<0,"red","green"))')
    reached_col, icp_col = d.col('reached'), d.col('in_icp')
    cards.append(dict(
        label='ACCOUNTS REACHED · % OF IN-ICP', status=s4, pill='', big=f'={reach}', big_nf=PCT,
        rows=[('vs 7 days ago', f'=IF({reach_pts}="","—",{signed(reach_pts, "0")}&" pts")', t4a, None),
              ('accounts reached', f'=IF({reach}="—","—",TEXT(N({reached}),"#,##0")&" of "&TEXT({icp},"#,##0"))',
               None, None)],
        chart=spark_line(f'ARRAYFORMULA(FILTER(IFERROR({reached_col}/{icp_col},0),{within},{icp_col}>0))')))

    # 5. break-through: people contacted at searched accounts over people found, all days (ignores dates)
    sc_all = h.add('contacted at searched accounts, all days', d.upto('searched_contacted', today))
    pf_all = h.add('people found, all days', d.upto('found', today))
    bt = h.add('break-through %', f'IF({pf_all}=0,"—",{sc_all}/{pf_all})')
    sc_then = h.add('contacted at searched accounts, to 7 days ago', d.upto('searched_contacted', f'{today}-7'))
    pf_then = h.add('people found, to 7 days ago', d.upto('found', f'{today}-7'))
    bt_pts = h.add('break-through minus 7 days ago (pts)',
                   f'IF(OR({bt}="—",{pf_then}=0),"",ROUND(100*({bt}-{sc_then}/{pf_then})))')
    s5 = h.add('status: break-through', f'IF({bt}="—","gray","green")')
    t5a = h.add('tone: break-through vs 7 days ago', f'IF({bt_pts}="","ink",IF({bt_pts}<0,"red","green"))')
    cards.append(dict(
        label='BREAK-THROUGH % · OF PEOPLE FOUND', status=s5, pill='', big=f'={bt}', big_nf=PCT,
        rows=[('vs 7 days ago', f'=IF({bt_pts}="","—",{signed(bt_pts, "0")}&" pts")', t5a, None),
              ('people contacted', f'=IF({bt}="—","—",TEXT({sc_all},"#,##0")&" of "&TEXT({pf_all},"#,##0"))',
               None, None)],
        chart=spark_line(f'ARRAYFORMULA(FILTER(IFERROR({d.running("searched_contacted")}/'
                         f'{d.running("found")},0),{within}))')))

    # 6. conversations per 100 emails in the picked dates, against the target
    es = h.add('emails sent in range', d.total('emails', lo, hi))
    rate = h.add('conversations per 100 emails', f'IF({known},IF({es}=0,"—",100*{conv_r}/{es}),"—")')
    conv_p = h.add('conversations, previous period', d.total('conversations', plo, phi))
    es_p = h.add('emails sent, previous period', d.total('emails', plo, phi))
    rate_p = h.add('conversations per 100 emails, previous period',
                   f'IF({known},IF({es_p}=0,"—",100*{conv_p}/{es_p}),"—")')
    rate_delta = h.add('rate minus previous', f'IF(OR({rate}="—",{rate_p}="—"),"",{rate}-{rate_p})')
    target = h.add('target conversations per 100 emails', f'{TARGET_RATE}')
    s6 = h.add('status: conversation rate', f'IF({rate}="—","gray",IF({rate}>={target},"green","red"))')
    t6a = h.add('tone: rate vs previous', f'IF({rate_delta}="","ink",IF({rate_delta}<0,"red","green"))')
    wk_lo, wk_hi = f'{hi}-7*wk-6', f'{hi}-7*wk'
    weekly = (f'MAP(SEQUENCE(6,1,5,-1),LAMBDA(wk,IFERROR(100*{d.total("conversations", wk_lo, wk_hi)}/'
              f'{d.total("emails", wk_lo, wk_hi)},0)))')
    cards.append(dict(
        label='CONVERSATIONS PER 100 EMAILS · YOUR DATES', status=s6,
        pill=f'=IF({s6}="green","ABOVE TARGET",IF({s6}="red","BELOW TARGET",""))', big=f'={rate}', big_nf=RATE,
        rows=[(vs_prev, f'=IF({rate_delta}="","—",{signed(rate_delta, "0.0#", 2)})', t6a, None),
              ('target', f'={target}', None, TWO_DP)],
        chart=f'=IF({known},{spark_columns(weekly)[1:]},"No data yet")'))
    return cards, subtitle


def prospecting_requests(old_id: int | None, daily_id: int | None) -> list[dict]:
    """The whole rebuild as one batchUpdate request list. old_id: the current
    Prospecting tab's sheetId (None = no such tab); daily_id: the Daily tab's
    sheetId (None = missing, nothing to hide)."""
    h = Helpers()
    cards, subtitle = prospecting_cards(h)
    n_card_rows = (len(cards) + 1) // 2
    body = layout(TAB_ID, n_card_rows) + header(TAB_ID, TAB, subtitle)
    rules = []
    for i, c in enumerate(cards):
        row = TOP + (i // 2) * (len(CARD_ROWS) + 1)
        cells, card_rules = card(TAB_ID, row, LEFT if i % 2 == 0 else RIGHT, c)
        body += cells
        rules += card_rules
    body += h.requests(TAB_ID)
    body += [{'addConditionalFormatRule': {**r['addConditionalFormatRule'], 'index': k}} for k, r in enumerate(rules)]
    body.append({'updateDimensionProperties': {'range': {'sheetId': TAB_ID, 'dimension': 'COLUMNS',
                                                         'startIndex': NAME_COL, 'endIndex': GRID_COLS},
                                               'properties': {'hiddenByUser': True}, 'fields': 'hiddenByUser'}})
    rows = max(len(heights(n_card_rows)) + 10, len(h.rows) + 5)
    head = [{'deleteSheet': {'sheetId': old_id}}] if old_id is not None else []
    head.append({'addSheet': {'properties': {'title': TAB, 'sheetId': TAB_ID, 'index': 0, 'gridProperties': {
        'rowCount': rows, 'columnCount': GRID_COLS, 'hideGridlines': True}}}})
    head.append({'updateSpreadsheetProperties': {'properties': {'timeZone': TIME_ZONE}, 'fields': 'timeZone'}})
    if daily_id is not None:
        head.append({'updateSheetProperties': {'properties': {'sheetId': daily_id, 'hidden': True}, 'fields': 'hidden'}})
    return head + body


# ------------------------------------------------------------------- the sheet

class Gsheets(sh.GsheetsCLI):
    """`~/bin/gsheets` plus the three commands this tool needs beyond get:
    tabs, sheet-id and batch (spreadsheets.batchUpdate; the Cursor VM's
    helper has no batch, so --apply runs on the laptop or the box)."""

    def _run(self, *args, stdin=None) -> str:
        res = subprocess.run([self.binary, *args], input=stdin, capture_output=True, text=True,
                             check=False, timeout=120)
        if res.returncode != 0:
            raise sh.SheetError(self._first_line(res.stderr or res.stdout, f'gsheets {args[0]} failed'))
        return res.stdout

    def tabs(self) -> list[str]:
        return [t for t in self._run('tabs', self.sheet_id).splitlines() if t.strip()]

    def tab_id(self, title: str) -> int:
        return int(self._run('sheet-id', self.sheet_id, title).strip())

    def batch(self, requests: list[dict]) -> str:
        if self.dry_run:
            raise sh.SheetError('dry run: refusing to write')
        return self._first_line(self._run('batch', self.sheet_id, stdin=json.dumps(requests)), 'applied')


def read_meta(client) -> dict:
    """Read-only: tab titles in order, the Prospecting and Daily sheetIds,
    and Daily's header row."""
    tabs = client.tabs()
    meta = {'tabs': tabs, 'old_id': None, 'daily_id': None, 'daily_header': None}
    if TAB in tabs:
        meta['old_id'] = client.tab_id(TAB)
    if DAILY in tabs:
        meta['daily_id'] = client.tab_id(DAILY)
        rows = client.get(f'{DAILY}!1:1')
        meta['daily_header'] = [str(v).strip() for v in (rows[0] if rows else [])]
    return meta


def problems(meta: dict | None) -> list[str]:
    """Why --apply must not run yet (empty = it may)."""
    if meta is None:
        return ['the sheet could not be read']
    if meta['daily_id'] is None:
        return [f'no {DAILY} tab yet: run `python3 context/process/workflows/batch/batch_log.py sync --apply` first']
    need = list(DAILY_HEADERS.values()) + [SYNCED]
    missing = [x for x in need if x not in (meta['daily_header'] or [])]
    return [f'{DAILY} is missing header(s): ' + ', '.join(missing)] if missing else []


def summary(meta: dict | None, reqs: list[dict]) -> list[str]:
    kinds: dict[str, int] = {}
    for r in reqs:
        k = next(iter(r))
        kinds[k] = kinds.get(k, 0) + 1
    helper_rows = next(len(r['updateCells']['rows']) for r in reqs
                       if 'updateCells' in r and r['updateCells']['start']['columnIndex'] == NAME_COL)
    labels = [c['label'] for c in prospecting_cards(Helpers())[0]]
    if meta is None:
        where = 'sheet not read'
    elif meta['old_id'] is not None:
        where = f"replaces the current tab (sheetId {meta['old_id']}, index {meta['tabs'].index(TAB)})"
    else:
        where = 'new tab; every other tab shifts right by one'
    if meta is None:
        daily = 'not read'
    elif meta['daily_id'] is None:
        daily = 'MISSING (batch_log sync --apply creates it)'
    else:
        daily = f"sheetId {meta['daily_id']}, hidden by this run"
    out = [f'  tab        {TAB} (sheetId {TAB_ID}) at index 0: {where}',
           f'  daily      {DAILY}: {daily}']
    if meta and meta['daily_id'] is not None:
        need = list(DAILY_HEADERS.values()) + [SYNCED]
        missing = [x for x in need if x not in meta['daily_header']]
        out.append(f'  headers    {len(need) - len(missing)} of {len(need)} found'
                   + (f"; missing: {', '.join(missing)}" if missing else ''))
    out += [f'  time zone  spreadsheet set to {TIME_ZONE}',
            f'  cards      {len(labels)}: ' + ' | '.join(labels),
            f'  helpers    {helper_rows} hidden cells in {a1_col(NAME_COL)}:{a1_col(VALUE_COL)}, '
            f"{kinds.get('addConditionalFormatRule', 0)} colour rules",
            f'  requests   {len(reqs)} in one gsheets batch call: '
            + ', '.join(f'{k} {v}' for k, v in sorted(kinds.items(), key=lambda kv: -kv[1]))]
    return out


def run(client, apply: bool = False, dump: str | None = None, out=print) -> int:
    meta, err = None, None
    try:
        meta = read_meta(client)
    except sh.SheetError as e:
        err = str(e)
    reqs = prospecting_requests(meta['old_id'] if meta else None, meta['daily_id'] if meta else None)
    out(f"sheet_tabs prospecting: {'apply' if apply else 'dry run, nothing written'}"
        + (f' (could not read the sheet: {err})' if err else ''))
    for line in summary(meta, reqs):
        out(line)
    if dump:
        os.makedirs(os.path.dirname(os.path.abspath(dump)), exist_ok=True)
        with open(dump, 'w', encoding='utf-8') as f:
            json.dump(reqs, f, indent=1, ensure_ascii=False)
        out(f'  dumped     {dump}')
    if not apply:
        return 0
    why = problems(meta)
    if why:
        for w in why:
            out(f'  refused    {w}')
        return 1
    try:
        out('  ' + client.batch(reqs))
    except sh.SheetError as e:
        out(f'  failed     {e}')
        return 1
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog='python3 -m tools.health.sheet_tabs', description=__doc__.split('\n\n')[0])
    p.add_argument('tab', choices=['prospecting'])
    p.add_argument('--apply', action='store_true', help='(re)create the tab; without it nothing is written')
    p.add_argument('--dump', metavar='PATH', help='write the request list as JSON')
    p.add_argument('--sheet', default=SHEET_ID, help='spreadsheet id (default: the Outreach Planner)')
    a = p.parse_args(argv)
    return run(Gsheets(sheet_id=a.sheet, dry_run=not a.apply), apply=a.apply, dump=a.dump)


if __name__ == '__main__':
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool='health.sheet_tabs'))
