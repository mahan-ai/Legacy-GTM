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

import json
import os
import subprocess
from datetime import date

from . import models
from .models import (
    CampaignRow, Demand, IGNORED_SHEET_ROWS, SHEET_CHANNEL_ROWS, SHEET_LANE_ROWS,
)

DEFAULT_SHEET_ID = '1kQGmoW1n1RA4n_nzf9867MzVTI272-hhx_TMU48no90'
# BM20 (2026-09-16): the LinkedIn block adds rows 10-16 (blank separator,
# 'LinkedIn' section label, four lane rows, 'LinkedIn total') below the
# email lanes' row 9 'Total'. Row numbering (`sheet_row = offset + 3`) is
# unchanged and still correct for every row in the wider range.
DEMAND_RANGE_FMT = "'{tab}'!A1:BM20"
CAMPAIGNS_RANGE = 'Campaigns!A1:N60'


class SheetError(RuntimeError):
    """Raised for anything that stops a sheet read or write — a bad range, a
    non-zero `gsheets` exit, or a caller refusing to write in dry-run."""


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


def _parse_int(value) -> int | None:
    text = str(value).strip() if value is not None else ''
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


# -------------------------------------------------------------------- reader

def read_demand(client, day: date) -> tuple[list[Demand], list[tuple[str, str]]]:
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
    """
    rows = client.get(DEMAND_RANGE_FMT.format(tab=month_tab(day)))
    header = rows[0] if rows else []
    lane_rows = rows[2:] if len(rows) > 2 else []

    cols = day_columns(header, day)
    if cols is None:
        stops: list[tuple[str, str]] = []
        for row in lane_rows:
            label = (row[0] if row else '') or ''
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
        label = (row[0] if row else '') or ''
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
        if planned is None or planned <= 0:
            stops.append((label, 'demand:no_demand'))
            continue
        e_raw = row[e_idx] if e_idx < len(row) else ''
        executed = _parse_int(e_raw) or 0
        channel = SHEET_CHANNEL_ROWS.get(label, 'Email')
        demands.append(Demand(lane=lane, label=label, planned=planned, executed=executed,
                              row=sheet_row, p_col=p_col, e_col=e_col, channel=channel))
    return demands, stops


def read_campaigns(client, *, provider: str | None = None) -> list[CampaignRow]:
    """ONE `get()` of the Campaigns tab. Row 1 is the header; skip it and
    any row whose first cell is blank (rows 26/31/36 come back as `[]` —
    verified live). Rows are RAGGED: some carry only 8 cells (no required
    vars, no live) — never index blind, and under `provider='smartlead'` a
    row shorter than 11 cells yields an EMPTY `campaign_id` rather than an
    error (route then stops those rows with its existing
    `route:no_live_row`/`route:unrouted_segment` codes — that is the
    correct, ledgered behaviour, not a crash). A LinkedIn row is ragged
    too (12 cells when column M is still blank) — same story,
    `route:no_campaign_id` until its campaign id is written there.

    The EMAIL id cell is PROVIDER-SELECTED exactly as before: column B
    (`instantly_id`) under `instantly`, column K (`Smartlead id`) under
    `smartlead`. `provider=None` resolves from `SENDING_PROVIDER` in the
    environment, same as every other caller in this repo. An unrecognised
    provider name raises `SheetError` rather than silently reading the
    wrong column. `SENDING_PROVIDER` selects the EMAIL provider only. A
    LinkedIn row (`channel == 'LinkedIn'`) belongs to the LinkedIn engine
    (Unipile + Convex, tools/linkedin/, provider unipile) and always reads
    its id from column M (the LinkedIn engine's campaign id) regardless of
    `SENDING_PROVIDER`, so the email id-column selection never applies to
    it. Column M is read by position only; its header text is never read.

    `channel` (column L) is kept VERBATIM — `(cell(COL_CHANNEL) or 'Email'
    ).strip() or 'Email'` — never coerced: an unrecognised spelling falls
    through to `route:channel_mismatch` downstream, it is never silently
    read as Email.

    `approach`/`use_case`/`function` are parsed off the campaign NAME
    (column A) for an EMAIL row; `target_level`/`persona`/`employee_range`
    come from their own columns, never the name — rows 23-25/39 have
    `Coordinator` in the name and `Supervisor` in column F, and the column
    wins. A LinkedIn row (`channel == 'LinkedIn'`, or a name starting
    `li/`) parses differently: strip the leading `li` token, `approach` is
    the next token (the lane), `variant` is the last token (`'note'` /
    `'no-note'`), `function` is always `None` (no function segment in a
    LinkedIn campaign name), and `use_case` comes from column H — the ONE
    place column H is authoritative — falling back to the variant token
    only when H is blank or `'-'`. Without the `li/` branch, `li/podcast/
    L4/Owner/no-note` would parse `approach='li'` and route to nobody.

    `target_levels`/`personas` are the comma-split, stripped, non-empty
    tokens of columns E/F — for EVERY row, not only LinkedIn ones — so a
    row whose level or persona cell holds a list (`'L3,L4'`,
    `'Ops,Leasing,Maintenance'`) can be matched against any member
    (`route._row_applies`). `target_level`/`persona` keep the raw cell text
    unchanged, for reporting.
    """
    from tools.ingest.provider import resolved_name
    from tools.ingest.campaign_reconcile import id_index

    name = provider or resolved_name()
    try:
        id_col = id_index(name)
    except ValueError:
        raise SheetError(f"SENDING_PROVIDER={name!r} has no campaign-id column on the "
                         f"Campaigns tab") from None

    # Local constants (sheet.py's own, per this package's spec — never
    # taught to `tools.ingest.campaign_reconcile.id_index`, which is the
    # ingest tool's file and selects EMAIL id columns only).
    COL_CHANNEL = 11       # L
    COL_LINKEDIN_ID = 12   # M, the LinkedIn engine's campaign id
    COL_USE_CASE = 7       # H

    rows = client.get(CAMPAIGNS_RANGE)
    data_rows = rows[1:] if rows else []

    out: list[CampaignRow] = []
    for offset, row in enumerate(data_rows):
        sheet_row = offset + 2  # row 1 is the header
        if not row or not (row[0] or '').strip():
            continue

        def cell(i: int) -> str:
            return row[i] if i < len(row) else ''

        name = (cell(0) or '').strip()
        niche = (cell(2) or '').strip()
        sub_niches = tuple(t.strip() for t in (cell(3) or '').split(',') if t.strip())
        target_level = (cell(4) or '').strip()
        persona = (cell(5) or '').strip()
        employee_range = (cell(6) or '').strip()
        required_vars = tuple(t.strip() for t in (cell(8) or '').split(',') if t.strip())
        live = (cell(9) or '').strip().upper() == 'TRUE'
        channel = (cell(COL_CHANNEL) or 'Email').strip() or 'Email'

        campaign_id = ((cell(COL_LINKEDIN_ID) or '').strip() if channel == 'LinkedIn'
                       else (cell(id_col) or '').strip())

        tokens = name.split('/')
        is_linkedin_row = channel == 'LinkedIn' or (tokens and tokens[0] == 'li')
        if is_linkedin_row:
            li_tokens = tokens[1:] if tokens and tokens[0] == 'li' else tokens
            approach = li_tokens[0].strip().lower() if li_tokens else ''
            variant = li_tokens[-1].strip().lower() if li_tokens else None
            function = None
            use_case_cell = (cell(COL_USE_CASE) or '').strip().lower()
            use_case = use_case_cell if use_case_cell and use_case_cell != '-' else variant
        else:
            approach = tokens[0].strip().lower() if tokens and tokens[0] else ''
            use_case = name.rstrip('/').rsplit('/', 1)[-1].strip().lower() if name else ''
            function = tokens[1].strip() if len(tokens) == 6 else None
            variant = None

        target_levels = tuple(t.strip() for t in target_level.split(',') if t.strip())
        personas = tuple(t.strip() for t in persona.split(',') if t.strip())

        out.append(CampaignRow(
            name=name, campaign_id=campaign_id, niche=niche, sub_niches=sub_niches,
            target_level=target_level, persona=persona, employee_range=employee_range,
            use_case=use_case, required_vars=required_vars, live=live,
            approach=approach, function=function, row=sheet_row,
            channel=channel, variant=variant, target_levels=target_levels,
            personas=personas,
        ))
    return out


# -------------------------------------------------------------------- writer

def write_executed(client, day: date, demands: list[Demand], executed: dict[str, int],
                   *, apply: bool, force: bool) -> list[dict]:
    """One `update()` per lane, cell `f'{d.e_col}{d.row}'` on the month tab.

    `apply=False` computes everything and writes nothing (`written` stays
    `False` on every row) — the dry-run default the whole repo obeys. The
    caller (not this function) is what turns "previous non-empty and force"
    into a `writeback:overwrote` ledger flag, since it already holds both
    `d.executed` and `force`.

    `executed` is keyed by `models.lane_key(d.channel, d.lane)`, never a
    bare lane — a LinkedIn Demand's E cell (rows 12-15) is looked up and
    written independently of the email Demand sharing the same lane name,
    so a LinkedIn podcast count never lands in the email Podcast row or
    vice versa. Every other part of this function is unchanged: each
    Demand already carries its own row/E-column, so the LinkedIn block's
    cells write themselves once the lookup key is right.
    """
    tab = month_tab(day)
    results = []
    for d in demands:
        cell = f'{d.e_col}{d.row}'
        value = executed.get(models.lane_key(d.channel, d.lane), 0)
        stop = None
        detail = None

        if value == 0:
            stop = 'writeback:nothing_executed'
        elif d.executed not in (0, value) and not force:
            stop = 'writeback:already_written'

        written = False
        if stop is None and apply:
            try:
                client.update(f"'{tab}'!{cell}", [[value]])
                written = True
            except SheetError as e:
                stop = 'writeback:sheet_error'
                detail = str(e)[:160]

        row = {'lane': d.lane, 'label': d.label, 'cell': cell,
               'previous': d.executed, 'value': value, 'written': written, 'stop': stop}
        if detail is not None:
            row['detail'] = detail
        results.append(row)
    return results
