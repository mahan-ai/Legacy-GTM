"""
The only module in tools/planner that talks to Google Sheets, and it does it
ONLY through `~/bin/gsheets` (never a personal token, never a service
account, never the Sheets MCP) — that binary is what acts as
crm@naironai.com, the same helper `google-docs-crm` and the swarm's Sheets
work already use.

Injectable seam, the same pattern `tools/finder/apify.py` sets: `GsheetsCLI`
shells out for real, `FixtureSheet` serves recorded rows and records writes
in memory — so every reader/writer function above can be tested with zero
network and zero subprocess.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
from datetime import date

from . import models
from .models import (
    CampaignRow, DAILY_TOTAL_ROWS, DEFAULT_MAX_PER_LEVEL, DEFAULT_SHARE_51_250, DailyTotal,
    Demand, IGNORED_SHEET_ROWS, RULE_MAX_PER_LEVEL, RULE_SHARE_51_250, SHEET_CHANNEL_ROWS,
    SHEET_LANE_ROWS,
)

DEFAULT_SHEET_ID = '1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90'
# BM20 (2026-09-16): the LinkedIn block adds rows 10-16 (blank separator,
# 'LinkedIn' section label, four lane rows, 'LinkedIn total') below the
# email lanes' row 9 'Total'. Row numbering (`sheet_row = offset + 3`) is
# unchanged and still correct for every row in the wider range.
DEMAND_RANGE_FMT = "'{tab}'!A1:BM20"
# The Batches tab (context/process/workflows/batch/batch_log.py, 2026-10-15):
# one row per batch per day sent; every month-tab E cell is a SUMIFS over it.
BATCHES_TAB = 'Batches'
# Wide on purpose: columns are resolved by header (`campaign_columns`), so
# the range only has to be big enough to hold the tab — 54 rows x 17 columns
# on 2026-10-04.
CAMPAIGNS_RANGE = 'Campaigns!A1:Z500'
# The planner sheet's Rules tab: key/value rows under a `Rule | Value`
# header (C5, 2026-10-05). Today one row: `Max people per level per account`.
RULES_RANGE = 'Rules!A1:B50'


class SheetError(RuntimeError):
    """Raised for anything that stops a sheet read or write — a bad range, a
    non-zero `gsheets` exit, or a caller refusing to write in dry-run."""


class LaneRowError(SheetError):
    """`locate_e_cell` could not name exactly one row (or the day's E
    column) to write to. `reason` is the closed `writeback:*` code."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason


# ------------------------------------------------------------------- clients

class GsheetsCLI:
    """Shells out to `~/bin/gsheets` (or `$GSHEETS_BIN`) for every call.
    Never prints stderr in full — only its first line, so a token or a
    stack trace from the helper never lands in a run report or a log."""

    def __init__(self, sheet_id: str = DEFAULT_SHEET_ID, binary: str | None = None,
                 dry_run: bool = True) -> None:
        self.sheet_id = sheet_id
        self.binary = binary or os.environ.get('GSHEETS_BIN') or os.path.expanduser('~/bin/gsheets')
        self.dry_run = dry_run

    @staticmethod
    def _first_line(text: str | None, fallback: str) -> str:
        for line in (text or '').splitlines():
            if line.strip():
                return line.strip()
        return fallback

    def get(self, a1: str) -> list[list]:
        """One `gsheets get` call, parsed as JSON. Rows come back RAGGED —
        the API truncates trailing empties — so every caller must index
        defensively, never assume a row's length."""
        result = subprocess.run(
            [self.binary, 'get', self.sheet_id, a1],
            capture_output=True, text=True, check=False, timeout=120,
        )
        if result.returncode != 0:
            raise SheetError(self._first_line(result.stderr, 'gsheets get failed'))
        return json.loads(result.stdout)

    def update(self, a1: str, values: list[list]) -> None:
        if self.dry_run:
            raise SheetError('dry run: refusing to write')
        result = subprocess.run(
            [self.binary, 'update', self.sheet_id, a1, json.dumps(values)],
            capture_output=True, text=True, check=False, timeout=120,
        )
        if result.returncode != 0:
            raise SheetError(self._first_line(result.stderr, 'gsheets update failed'))


class FixtureSheet:
    """A deterministic, network-free stand-in for `GsheetsCLI`. `get()`
    serves whatever was recorded for that exact A1 range; `update()` never
    shells out, it only records what would have been sent."""

    def __init__(self, ranges: dict[str, list[list]], dry_run: bool = True) -> None:
        self.ranges = dict(ranges)
        self.dry_run = dry_run
        self.writes: list[tuple[str, list[list]]] = []

    @classmethod
    def from_dir(cls, directory: str) -> 'FixtureSheet':
        """Reads every `*.json` in `directory` whose top level is
        `{"<A1 range>": rows}` and merges them into one range table.

        Two files naming the SAME A1 range raises rather than silently
        letting whichever sorts last win (`dict.update`'s own behaviour) —
        that silent shadow is exactly what made
        `tools/planner/fixtures/sheet_no_day.json` unreachable through
        `--fixtures tools/planner/fixtures` while `sheet_sep_2026.json` sat
        in the same directory naming the same `'Sep 2026'!A1:BM20` key.
        Fixtures that legitimately need two versions of one range belong in
        two DIRECTORIES (`fixtures/no_day/`, say), never two files in one.
        """
        merged: dict[str, list[list]] = {}
        for name in sorted(os.listdir(directory)):
            if not name.endswith('.json'):
                continue
            with open(os.path.join(directory, name)) as f:
                doc = json.load(f)
            collisions = set(doc) & set(merged)
            if collisions:
                raise SheetError(
                    f'{name}: range(s) {sorted(collisions)} already defined by another '
                    f'fixture file in {directory} — split them into separate directories'
                )
            merged.update(doc)
        return cls(merged)

    def get(self, a1: str) -> list[list]:
        if a1 not in self.ranges:
            raise SheetError(f'unknown range: {a1}')
        return self.ranges[a1]

    def update(self, a1: str, values: list[list]) -> None:
        self.writes.append((a1, values))


# ------------------------------------------------------------------- helpers

def month_tab(day: date) -> str:
    """`date(2026, 9, 15)` -> `'Sep 2026'`."""
    return day.strftime('%b %Y')


def col_letter(index: int) -> str:
    """1-based column index -> spreadsheet column letters. `1` -> `'A'`,
    `30` -> `'AD'`."""
    letters = ''
    n = index
    while n > 0:
        n, remainder = divmod(n - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _col_index(letter: str) -> int:
    """Inverse of `col_letter`: spreadsheet letters -> 0-based index."""
    n = 0
    for ch in letter:
        n = n * 26 + (ord(ch.upper()) - 64)
    return n - 1


def day_columns(header: list[str], day: date) -> tuple[str, str] | None:
    """Match `header` (sheet row 1) against the day's label in both the
    non-padded (`'Sep 15'`) and zero-padded (`'Sep 05'`) forms, case- and
    whitespace-insensitively. The matched 0-based index `i` is the P column
    (`col_letter(i + 1)`); E is `col_letter(i + 2)`. `None` when the day is
    absent from the header — the whole run has no demand that day."""
    candidates = {day.strftime('%b %d').strip().lower()}
    try:
        candidates.add(day.strftime('%b %-d').strip().lower())
    except ValueError:
        pass  # %-d isn't portable everywhere; the %d form still matches two-digit days
    for i, cell in enumerate(header):
        if (cell or '').strip().lower() in candidates:
            return col_letter(i + 1), col_letter(i + 2)
    return None


def _label(row) -> str:
    """Column A of a month-tab row, exactly as `read_demand` reads it — the
    lane row's identity."""
    return (row[0] if row else '') or ''


def _parse_int(value) -> int | None:
    text = str(value).strip() if value is not None else ''
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


# -------------------------------------------------------------------- reader

def read_demand(client, day: date, *, include_unplanned: bool = False,
                ) -> tuple[list[Demand], list[tuple[str, str]]]:
    """ONE `get()` of the month tab. Row 1 is day headers (merged, so every
    second cell is `''`), row 2 is `'P'`/`'E'`, rows 3-9 are the email lane
    labels in column A with row 9 `'Total'`, row 10 is blank, row 11 is the
    `'LinkedIn'` section label (column A only), rows 12-15 are the four
    LinkedIn lane rows, and row 16 is `'LinkedIn total'`
    (2026-09-16 — `context/process/11-linkedin-heyreach.md`). `channel`
    comes from `SHEET_CHANNEL_ROWS` (default `'Email'`); the blank row 10
    (label `''`) and rows 11/16 are dropped by `IGNORED_SHEET_ROWS`, never
    ledger units, exactly like the email block's own `'Total'` row.

    If `day_columns()` finds nothing, the whole run has no demand: every
    non-ignored row in the tab stops `demand:no_day_column` and no `Demand`
    is produced at all — there is no P/E column to read a number from.

    `include_unplanned=True` (write-back, 2026-10-05) also returns a lane row
    whose P is blank or 0, as a `Demand` with `planned=0`: under Share %
    allocation a lane with no P still gets sends, and its E row is what the
    `Total` row's E sums, so its E must be written too.
    """
    rows = client.get(DEMAND_RANGE_FMT.format(tab=month_tab(day)))
    header = rows[0] if rows else []
    lane_rows = rows[2:] if len(rows) > 2 else []

    cols = day_columns(header, day)
    if cols is None:
        stops: list[tuple[str, str]] = []
        for row in lane_rows:
            label = _label(row)
            if not label or label in IGNORED_SHEET_ROWS:
                continue
            stops.append((label, 'demand:no_day_column'))
        return [], stops

    p_col, e_col = cols
    p_idx, e_idx = _col_index(p_col), _col_index(e_col)

    demands: list[Demand] = []
    stops = []
    for offset, row in enumerate(lane_rows):
        sheet_row = offset + 3  # rows 1-2 are headers; lane rows start at row 3
        label = _label(row)
        if not label or label in IGNORED_SHEET_ROWS:
            continue
        if label not in SHEET_LANE_ROWS:
            stops.append((label, 'demand:unknown_lane'))
            continue
        lane = SHEET_LANE_ROWS[label]
        if lane is None:
            stops.append((label, 'demand:lane_dropped'))
            continue
        p_raw = row[p_idx] if p_idx < len(row) else ''
        planned = _parse_int(p_raw)
        if (planned is None or planned <= 0) and not include_unplanned:
            stops.append((label, 'demand:no_demand'))
            continue
        e_raw = row[e_idx] if e_idx < len(row) else ''
        executed = _parse_int(e_raw) or 0
        channel = SHEET_CHANNEL_ROWS.get(label, 'Email')
        demands.append(Demand(lane=lane, label=label, planned=max(planned or 0, 0),
                              executed=executed,
                              row=sheet_row, p_col=p_col, e_col=e_col, channel=channel))
    return demands, stops


def e_lanes(demands: list[Demand], stops: list[tuple[str, str]]) -> set[str]:
    """`models.lane_key`s that have a row on the month tab for the day, P
    filled or blank: the lanes whose sends write-back can record, and so
    the only lanes whose sends ever lower the `Total` row's remaining."""
    out = {models.lane_key(d.channel, d.lane) for d in demands}
    for label, reason in stops:
        if reason == 'demand:no_demand':
            out.add(models.lane_key(SHEET_CHANNEL_ROWS.get(label, 'Email'),
                                    SHEET_LANE_ROWS[label]))
    return out


def read_daily_totals(client, day: date) -> dict[str, DailyTotal]:
    """`{channel: DailyTotal}` for the day, from ONE `get()` of the month tab
    (C5, 2026-10-05). The allocator trims a batch to a channel's remaining
    total, so the total is read off the `Total` (email) and `LinkedIn total`
    rows — the numbers Luka actually plans in (Oct 5: 440 and 30).

    A total row that is gone, or whose P is blank, falls back to the sum of
    that channel's positive lane P (and those rows' E), `source='lane_sum'`,
    so a human deleting a total row degrades to today's lane numbers rather
    than to zero. No entry at all when the row is gone and the sum is 0. No
    day column -> `{}` (read_demand already stops every lane for that)."""
    rows = client.get(DEMAND_RANGE_FMT.format(tab=month_tab(day)))
    cols = day_columns(rows[0] if rows else [], day)
    if cols is None:
        return {}
    p_idx, e_idx = _col_index(cols[0]), _col_index(cols[1])

    def cell_int(row, idx: int) -> int | None:
        return _parse_int(row[idx]) if idx < len(row) else None

    totals: dict[str, DailyTotal] = {}
    for label, channel in DAILY_TOTAL_ROWS.items():
        hit = next(((n, row) for n, row in enumerate(rows[2:], start=3)
                    if _label(row).strip() == label), None)
        if hit is not None and cell_int(hit[1], p_idx) is not None:
            n, row = hit
            totals[channel] = DailyTotal(
                channel=channel, label=label, planned=cell_int(row, p_idx),
                executed=cell_int(row, e_idx) or 0, row=n, source='total_row')
            continue
        planned = executed = 0
        for row in rows[2:]:
            lane_label = _label(row)
            if SHEET_LANE_ROWS.get(lane_label) is None:
                continue
            if SHEET_CHANNEL_ROWS.get(lane_label, 'Email') != channel:
                continue
            p = cell_int(row, p_idx)
            if p is not None and p > 0:
                planned += p
                executed += cell_int(row, e_idx) or 0
        if hit is None and planned == 0:
            continue
        totals[channel] = DailyTotal(channel=channel, label=label, planned=planned,
                                     executed=executed, row=None, source='lane_sum')
    return totals


def read_rules(client) -> tuple[dict[str, str], str]:
    """The Rules tab as `{key: value}`, plus a note (`''` on success). ONE
    `get()`; the `Rule | Value` header row is skipped, blank keys are
    skipped, a ragged row reads value `''`, and the first row for a key
    wins. An unreadable tab never stops a plan — it returns `({}, note)`
    and every rule falls back to its default, with the note in the report."""
    try:
        rows = client.get(RULES_RANGE)
    except SheetError as e:
        return {}, f'Rules tab unreadable: {str(e)[:120]}'
    rules: dict[str, str] = {}
    for row in rows or []:
        key = str(row[0] if row else '').strip()
        if not key or key == 'Rule':
            continue
        value = str(row[1] if len(row) > 1 and row[1] is not None else '').strip()
        rules.setdefault(key, value)
    return rules, ''


def max_per_level(rules: dict[str, str]) -> tuple[int, str]:
    """`(n, source)` for `Max people per level per account`: the Rules tab's
    positive integer, else `DEFAULT_MAX_PER_LEVEL` with the reason in
    `source` so the report says why the default was used. The key matches
    like a Campaigns header (case, spaces, hyphens, underscores ignored)."""
    want = _norm_header(RULE_MAX_PER_LEVEL)
    raw = next((v for k, v in rules.items() if _norm_header(k) == want), None)
    if raw is None:
        return DEFAULT_MAX_PER_LEVEL, 'default: row missing'
    n = _parse_int(raw)
    if n is None or n <= 0:
        return DEFAULT_MAX_PER_LEVEL, f'default: not a positive integer ({raw!r})'
    return n, 'rules_tab'


def share_51_250(rules: dict[str, str]) -> tuple[int, str]:
    """`(percent, source)` for `51-250 share of each batch`: the Rules tab's
    whole number 0-100 (`50` or `50%`), else `DEFAULT_SHARE_51_250` with the
    reason in `source`, matched like `max_per_level`."""
    want = _norm_header(RULE_SHARE_51_250)
    raw = next((v for k, v in rules.items() if _norm_header(k) == want), None)
    if raw is None:
        return DEFAULT_SHARE_51_250, 'default: row missing'
    n = _parse_int(raw.strip().rstrip('%'))
    if n is None or not 0 <= n <= 100:
        return DEFAULT_SHARE_51_250, f'default: not a whole percent 0-100 ({raw!r})'
    return n, 'rules_tab'


# Every Campaigns-tab column `read_campaigns` reads, by its header text as it
# reads on the live tab (2026-10-04: Luka added `Approach`, `Offer` and
# `Department` and renamed `use-case` to `copy-angle`). Columns are found by
# HEADER, never by position, so a human moving or inserting a column cannot
# silently break routing — a header that goes missing raises `SheetError`
# naming it. `Offer` and `seat` exist on the tab but are not read.
CAMPAIGN_HEADERS = {
    'name': 'name',
    'status': 'Status',
    'approach': 'Approach',
    'use_case': 'copy-angle',
    'department': 'Department',
    'niche': 'niche',
    'sub_niche': 'sub-niche',
    'target_level': 'target_level',
    'persona': 'persona',
    'employee_range': 'Employee_range',
    'required_vars': 'required vars',
    'channel': 'channel',
    'linkedin_id': 'LinkedIn id',
}
# The EMAIL campaign-id column, selected by `SENDING_PROVIDER`.
EMAIL_ID_HEADERS = {'instantly': 'Instantly id', 'smartlead': 'Smartlead id'}
# Columns read when present, never required (C5, 2026-10-05): a tab from
# before `Share %` existed still parses, every row's share reading None.
# Repeated still raises — two Share % columns are as ambiguous as two ids.
# `Fallback` (R2, 2026-10-05): the next row's full name in a chain; a tab
# without it reads '' on every row (every row is a chain of one).
CAMPAIGN_OPTIONAL_HEADERS = {'share': 'Share %', 'fallback': 'Fallback'}


def _norm_header(text) -> str:
    """Lowercase, trimmed, and spaces/underscores/hyphens all read the same:
    `'Employee_range'`, `'employee range'` and `'employee-range'` match."""
    return re.sub(r'[\s_\-]+', ' ', str(text or '').strip().lower()).strip()


def campaign_columns(header: list, provider: str) -> dict[str, int]:
    """`{field: 0-based column index}` for every `CAMPAIGN_HEADERS` field plus
    `'email_id'` (the provider's id column), resolved off the header row.
    Raises `SheetError` naming every required header that is missing, or
    that appears more than once (ambiguous — never guess which one). An
    optional header (`CAMPAIGN_OPTIONAL_HEADERS`) that is absent is simply
    left out of the result; repeated, it raises like a required one."""
    positions: dict[str, list[int]] = {}
    for i, cell in enumerate(header or []):
        key = _norm_header(cell)
        if key:
            positions.setdefault(key, []).append(i)

    wanted = dict(CAMPAIGN_HEADERS, email_id=EMAIL_ID_HEADERS[provider])
    columns: dict[str, int] = {}
    missing: list[str] = []
    repeated: list[str] = []
    for field, text in wanted.items():
        hits = positions.get(_norm_header(text), [])
        if not hits:
            missing.append(text)
        elif len(hits) > 1:
            repeated.append(text)
        else:
            columns[field] = hits[0]
    for field, text in CAMPAIGN_OPTIONAL_HEADERS.items():
        hits = positions.get(_norm_header(text), [])
        if len(hits) > 1:
            repeated.append(text)
        elif hits:
            columns[field] = hits[0]
    if missing:
        raise SheetError(f'Campaigns tab header is missing required column(s): {missing}')
    if repeated:
        raise SheetError(f'Campaigns tab header repeats column(s): {repeated}')
    return columns


def read_campaigns(client, *, provider: str | None = None) -> list[CampaignRow]:
    """ONE `get()` of the Campaigns tab. Row 1 is the header; every column is
    found by its header text (`campaign_columns`), never by position. Skip
    any data row whose `name` is blank (rows 26/31/36 carry only a Status
    — verified live). Rows are RAGGED — the Sheets API drops trailing empty
    cells — so every cell read is bounds-checked: a missing cell reads
    `''`, never a crash (a row with no id cell yet reads an EMPTY
    `campaign_id`, which route stops `route:no_campaign_id`).

    `status` comes from the `Status` column through `models.parse_status`
    (Live / Planning / Archived; blank or unknown reads Planning), and the
    typed cell is kept as `status_raw`. Only a Live row routes
    (`CampaignRow.live`).

    The EMAIL id cell is PROVIDER-SELECTED: the `Instantly id` column under
    `instantly`, `Smartlead id` under `smartlead`. `provider=None` resolves
    from `SENDING_PROVIDER` in the environment, same as every other caller
    in this repo; an unrecognised provider raises `SheetError` rather than
    silently reading the wrong column. `SENDING_PROVIDER` selects the EMAIL
    provider only: a LinkedIn row (`channel == 'LinkedIn'`) always reads
    its id from the `LinkedIn id` column (the LinkedIn engine's campaign
    id, Unipile + Convex, tools/linkedin/).

    `channel` is kept VERBATIM (`cell or 'Email'`, stripped) — never
    coerced: an unrecognised spelling falls through to
    `route:channel_mismatch` downstream, it is never silently read as Email.

    **The columns are the source of truth, the name is a label**
    (2026-10-04). An EMAIL row's `approach` is the `Approach` column, its
    `use_case` the `copy-angle` column and its `function` the `Department`
    column; a blank (or `'-'`) cell falls back to the name — first token,
    last token, and the function segment of a six-token name (a five-token
    name has none, `None` = any function). The name must still AGREE with
    the columns, because dispatch's re-touch memory
    (`dispatch.use_case_token`, the name's last token) and the copy doc
    join on it: a Live or Planning email row whose `Approach` differs from
    the name's first token, or whose `copy-angle` differs from its last,
    carries `name_mismatch` (why, in words) and routes nobody
    (`route:row_name_mismatch`). Archived rows are exempt — they never
    route, and the old ones carry `copy-angle` values like
    `11-250/owner-reporting`.

    `target_level`/`persona`/`employee_range` come from their own columns,
    never the name. `persona` is description only — routing never compares
    it (`route._row_applies`).

    A LinkedIn row (`channel == 'LinkedIn'`, or a name starting `li/`) keeps
    its own grammar: strip the leading `li` token, the next token is the
    lane, `variant` is the last token (`'note'` / `'no-note'`), `use_case`
    falls back to the variant when `copy-angle` is blank or `'-'`. The
    columns win when filled — `Approach` only when it names a real lane
    (`models.LANES`; the live tab's archived LinkedIn rows say `li` there),
    `Department` when present (else `None`). No name check: a LinkedIn
    name's use-case token is its lane, by `use_case_token`'s own rule.

    `target_levels`/`personas` are the comma-split, stripped, non-empty
    tokens of `target_level`/`persona` — for EVERY row — so a cell holding a
    list (`'L3,L4'`) can be matched against any member
    (`route._row_applies`). `target_level`/`persona` keep the raw cell text
    unchanged, for reporting.

    **C5 (2026-10-05).** `share` is the `Share %` cell (`_parse_share`;
    optional header, `None` on every Archived row) and `share_raw` the
    trimmed cell. `departments` is the same department text that feeds
    `function`, comma-split (`'Leasing, Operations'` -> both); `()` is a
    wildcard. `function` keeps its old value for reports and old callers.

    **R2 (2026-10-05).** `fallback` is the `Fallback` cell as typed and
    trimmed (optional header, `''` when absent or blank): the full name of
    the next row in the chain. It is not resolved here; a name that points
    nowhere ends the chain at the walk and is listed in the plan report
    (`allocate.resolve_chain` / `bad_fallbacks`).
    """
    from tools.ingest.provider import resolved_name

    provider_name = provider or resolved_name()
    if provider_name not in EMAIL_ID_HEADERS:
        raise SheetError(f"SENDING_PROVIDER={provider_name!r} has no campaign-id column on "
                         f"the Campaigns tab")

    rows = client.get(CAMPAIGNS_RANGE)
    col = campaign_columns(rows[0] if rows else [], provider_name)
    data_rows = rows[1:] if rows else []

    out: list[CampaignRow] = []
    for offset, row in enumerate(data_rows):
        sheet_row = offset + 2  # row 1 is the header

        def cell(field: str) -> str:
            i = col.get(field)
            if i is None:   # an optional column the tab does not have
                return ''
            return str(row[i] or '').strip() if i < len(row) else ''

        name = cell('name')
        if not name:
            continue
        sub_niches = tuple(t.strip() for t in cell('sub_niche').split(',') if t.strip())
        target_level = cell('target_level')
        persona = cell('persona')
        required_vars = tuple(t.strip() for t in cell('required_vars').split(',') if t.strip())
        status_raw = cell('status')
        channel = cell('channel') or 'Email'

        campaign_id = cell('linkedin_id') if channel == 'LinkedIn' else cell('email_id')

        status = models.parse_status(status_raw)
        approach_cell = _filled(cell('approach')).lower()
        copy_angle = _filled(cell('use_case')).lower()
        department = _filled(cell('department')) or None

        tokens = name.split('/')
        is_linkedin_row = channel == 'LinkedIn' or tokens[0] == 'li'
        name_mismatch = ''
        if is_linkedin_row:
            li_tokens = tokens[1:] if tokens[0] == 'li' else tokens
            name_lane = li_tokens[0].strip().lower() if li_tokens else ''
            variant = li_tokens[-1].strip().lower() if li_tokens else None
            approach = approach_cell if approach_cell in models.LANES else name_lane
            function = department
            use_case = copy_angle or variant
        else:
            name_approach = tokens[0].strip().lower()
            name_use_case = name.rstrip('/').rsplit('/', 1)[-1].strip().lower()
            approach = approach_cell or name_approach
            use_case = copy_angle or name_use_case
            function = department or (tokens[1].strip() if len(tokens) == 6 else None)
            variant = None
            if status != models.STATUS_ARCHIVED:
                problems = []
                if approach != name_approach:
                    problems.append(f'Approach {approach!r} != name first token '
                                    f'{name_approach!r}')
                if use_case != name_use_case:
                    problems.append(f'copy-angle {use_case!r} != name last token '
                                    f'{name_use_case!r}')
                name_mismatch = '; '.join(problems)

        target_levels = tuple(t.strip() for t in target_level.split(',') if t.strip())
        personas = tuple(t.strip() for t in persona.split(',') if t.strip())
        departments = tuple(t.strip() for t in (function or '').split(',') if t.strip())
        share_raw = cell('share')
        share = None if status == models.STATUS_ARCHIVED else _parse_share(share_raw)

        out.append(CampaignRow(
            name=name, campaign_id=campaign_id, niche=cell('niche'), sub_niches=sub_niches,
            target_level=target_level, persona=persona, employee_range=cell('employee_range'),
            use_case=use_case, required_vars=required_vars,
            status=status, status_raw=status_raw,
            approach=approach, function=function, row=sheet_row,
            channel=channel, variant=variant, target_levels=target_levels,
            personas=personas, name_mismatch=name_mismatch,
            share=share, share_raw=share_raw, departments=departments,
            fallback=cell('fallback'),
        ))
    return out


def _parse_share(text) -> float | None:
    """One `Share %` cell -> a percentage number. `'50'`, `'50%'` and
    `' 20 '` all read 50/20; blank, `'-'`, unparseable or negative is
    `None` (the row gets no share, and the allocator says so)."""
    text = str(text or '').strip()
    if text.endswith('%'):
        text = text[:-1].strip()
    if text in ('', '-'):
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def _filled(text: str) -> str:
    """A cell's value, or `''` when it is blank or the tab's `'-'`
    placeholder — the one test for "this column says something"."""
    text = (text or '').strip()
    return '' if text == '-' else text


# -------------------------------------------------------------------- writer

def locate_e_cell(client, day: date, label: str) -> str:
    """`'AE7'`: the day's E cell in THE row whose column-A label is `label`,
    from a fresh read of the month tab — never the row `read_demand` saw at
    the start of the run, because a human may have sorted the tab since.
    The E column is re-resolved from the fresh header too.

    Raises `LaneRowError`: `writeback:no_lane_row` when no row carries the
    label, `writeback:ambiguous_lane` when two do, `writeback:no_day_column`
    when the day's column is gone."""
    rows = client.get(DEMAND_RANGE_FMT.format(tab=month_tab(day)))
    cols = day_columns(rows[0] if rows else [], day)
    if cols is None:
        raise LaneRowError('writeback:no_day_column',
                           f'no {day:%b %d} column in the header at write time')
    hits = [n for n, row in enumerate(rows[2:], start=3) if _label(row) == label]
    if not hits:
        raise LaneRowError('writeback:no_lane_row',
                           f'row_moved_not_found: no row labelled {label!r} at write time')
    if len(hits) > 1:
        raise LaneRowError('writeback:ambiguous_lane',
                           f'row_ambiguous: rows {", ".join(map(str, hits))} are all '
                           f'labelled {label!r} at write time')
    return f'{cols[1]}{hits[0]}'


def e_cells_are_formulas(client, day: date) -> bool | None:
    """True when the Batches tab exists: `batch_log.py setup` created it and
    turned every E cell into a SUMIFS over it (2026-10-15), so an E value
    must never be written. False when the month tab reads but the Batches
    tab does not (setup has not run: E are still plain values, written the
    old way). None when neither reads (cannot tell)."""
    try:
        client.get(f'{BATCHES_TAB}!A1:A1')
        return True
    except Exception:  # noqa: BLE001 - a missing tab and a failed read look alike here
        pass
    try:
        client.get(DEMAND_RANGE_FMT.format(tab=month_tab(day)))
        return False
    except Exception:  # noqa: BLE001
        return None


def write_executed(client, day: date, demands: list[Demand], executed: dict[str, int],
                   *, apply: bool, force: bool) -> list[dict]:
    """One `update()` per lane, into that lane's E cell on the month tab.

    **Refuses once E is formulas (2026-10-15).** With `apply=True` it first
    asks `e_cells_are_formulas`: when the Batches tab exists every lane stops
    `writeback:e_is_formula` and nothing is written, whoever calls (the
    `tools.planner writeback` CLI, `dispatch execute --planner-run`,
    daily-loop.js, or a machine on an old checkout's caller); when it cannot
    tell, `writeback:sheet_error`. Only before `batch_log.py setup` (no
    Batches tab) does it still write, which is writeback.py's fallback.

    **Every write re-reads the tab first** (`locate_e_cell`, 2026-10-04) and
    writes to the row whose column-A label is `d.label`, in the E column the
    fresh header names — never `d.row`/`d.e_col` from `read_demand`, because
    a human may have sorted the tab in between. A label that is gone or on
    two rows writes nothing and stops `writeback:no_lane_row` /
    `writeback:ambiguous_lane`, with a `row_moved_not_found` /
    `row_ambiguous` detail. `cell` in the result is the cell actually
    targeted.

    `apply=False` computes everything and writes nothing (`written` stays
    `False` on every row, and nothing is re-read) — the dry-run default the
    whole repo obeys. The caller (not this function) is what turns
    "previous non-empty and force" into a `writeback:overwrote` ledger
    flag, since it already holds both `d.executed` and `force`.

    `executed` is keyed by `models.lane_key(d.channel, d.lane)`, never a
    bare lane — a LinkedIn Demand's E cell is looked up and written
    independently of the email Demand sharing the same lane name, so a
    LinkedIn podcast count never lands in the email Podcast row or vice
    versa; the row lookup is by the full label ('Podcast' vs 'Podcast
    LinkedIn'), which keeps them apart after a sort too.
    """
    tab = month_tab(day)
    results = []
    formulas = 'unasked'
    for d in demands:
        cell = f'{d.e_col}{d.row}'
        value = executed.get(models.lane_key(d.channel, d.lane), 0)
        stop = None
        detail = None

        if value == 0:
            stop = 'writeback:nothing_executed'
        elif d.executed not in (0, value) and not force:
            stop = 'writeback:already_written'

        if stop is None and apply:
            if formulas == 'unasked':
                formulas = e_cells_are_formulas(client, day)
            if formulas is True:
                stop = 'writeback:e_is_formula'
                detail = ('E cells are SUMIFS formulas over the Batches tab since 2026-10-15; '
                          'use context/process/workflows/batch/writeback.py')
            elif formulas is None:
                stop = 'writeback:sheet_error'
                detail = 'cannot tell whether E is formulas (neither the Batches tab nor the month tab read)'

        written = False
        if stop is None and apply:
            try:
                cell = locate_e_cell(client, day, d.label)
                client.update(f"'{tab}'!{cell}", [[value]])
                written = True
            except LaneRowError as e:
                stop, detail = e.reason, str(e)
            except SheetError as e:
                stop = 'writeback:sheet_error'
                detail = str(e)[:160]

        row = {'lane': d.lane, 'label': d.label, 'cell': cell,
               'previous': d.executed, 'value': value, 'written': written, 'stop': stop}
        if detail is not None:
            row['detail'] = detail
        results.append(row)
    return results


# ---------------------------------------------------------------------- CLI
#
# The P-CELLS shared check (sales hook x magnet, CONTEXT.md §3.14, F22.6):
# every test round that changes the month tab's test-day P/E prints this
# line before and after, so the exact cell and value are in the evidence
# rather than eyeballed off a `gsheets get`. P lives on the month tab, read
# through `read_demand` exactly as the planner reads it; the `Daily` tab
# (batch_log's dashboard) has no P at all.


def demand_line(client, day: date, *, channel: str = 'Email', lane: str = 'sales') -> str:
    """`<T> · tab '<Mon YYYY>' · P cell <A1> = <n> · E cell <A1> = <n>` for
    one (channel, lane) row on `day`'s month tab — `sales` on `Email` by
    default, the one row this loop's test-day P sizes. Raises `SheetError`
    naming why when that row is not on the tab at all (no day column, or
    the lane is not on the tab that month)."""
    demands, stops = read_demand(client, day, include_unplanned=True)
    match = next((d for d in demands if d.channel == channel and d.lane == lane), None)
    if match is None:
        reason = next((r for label, r in stops if SHEET_CHANNEL_ROWS.get(label, 'Email') == channel
                       and SHEET_LANE_ROWS.get(label) == lane), 'no such row on the tab')
        raise SheetError(f'no {channel}:{lane} row for {day.isoformat()}: {reason}')
    return (f"{day.isoformat()} · tab '{month_tab(day)}' · "
            f"P cell {match.p_col}{match.row} = {match.planned} · "
            f"E cell {match.e_col}{match.row} = {match.executed}")


def _cmd_demand(args: argparse.Namespace) -> int:
    client = (FixtureSheet.from_dir(args.fixtures) if args.fixtures
             else GsheetsCLI(sheet_id=args.sheet_id, dry_run=True))
    day = date.fromisoformat(args.day)
    try:
        print(demand_line(client, day, channel=args.channel, lane=args.lane))
    except SheetError as e:
        print(f'ERROR: {e}')
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='python3 -m tools.planner.sheet')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_demand = sub.add_parser(
        'demand', help="print the P-CELLS line for one day's lane off the planner sheet's month tab")
    p_demand.add_argument('--day', required=True, help='YYYY-MM-DD')
    p_demand.add_argument('--lane', default='sales', help="the month-tab lane row (default 'sales')")
    p_demand.add_argument('--channel', default='Email', choices=('Email', 'LinkedIn'))
    p_demand.add_argument('--sheet-id', default=DEFAULT_SHEET_ID)
    p_demand.add_argument('--fixtures', help='read a FixtureSheet directory instead of a live gsheets read')
    p_demand.set_defaults(func=_cmd_demand)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())
