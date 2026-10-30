"""
Outreach Copy: the Hooks / Lead magnets / Hook x magnet / Follow-up assets
sheet, read, validated and turned into one small committed file
(`context/strategy/outreach-copy.yaml`) that every agent reads instead of
the sheet. Stdlib only, relative imports only, never `tools.planner` or
`tools.research` at top level (this module ships inside the Lambda zip and
`loads()` runs there via `magnet_context.load`) and PyYAML is never
imported — it is absent on the laptop, in the Lambda and on the Cursor VM, so
`dumps`/`loads` implement a small hand-rolled subset of YAML themselves
(spec `context/strategy/outreach-copy-contract.md`, and
`loops/sales-hook-magnet/CONTEXT.md` §3).

Contract summary (CONTEXT.md §3.1-§3.4):
  - One sheet (`SHEET_ID`), four tabs read through `RANGES`, plus the
    optional 'Email 1 by pair' tab (`OPTIONAL_RANGES`, Luka 2026-10-30):
    one email 1 per hook x magnet pair, slots only (`cfg.pair_emails`).
  - `build(raw, exported_at)` validates every row and returns
    `(OutreachCopy|None, list[Problem])`. `None` means at least one error.
  - `dumps`/`loads` round-trip an `OutreachCopy` through the YAML subset;
    `loads` recomputes the content version and raises `config:tampered` on
    any mismatch, so a hand edit of the committed file is always caught.
  - `load()`/`require_fresh()` are the two entry points every reader (the
    CLI, the planner, the reply Lambda, a batch run) actually calls.

Validation-code severity rule (CONTEXT.md §3.4): most `oc:*` codes are an
error on a Live row and only a warning on the same row when it is Idea or
Dropped — the sheet can hold draft garbage forever, it just can't go Live
with it. A short list of codes are always one severity regardless of the
row's status, because they are not about a row's content at all:
  - always an error: `oc:tab_unreadable`, `oc:range_full`,
    `oc:header_missing`, `oc:header_repeated`, `oc:matrix_header_bad`,
    `oc:matrix_unknown_hook`, `oc:matrix_unknown_magnet`, `oc:tick_bad`,
    `oc:tick_cross_approach` (structural: the row or column itself is
    unreadable, or two different approaches got ticked together, which is
    never valid no matter what either side's Status says);
  - always a warning: `oc:reply_notes_blank`, `oc:matrix_name_mismatch`,
    `oc:asset_status_unknown`, `oc:promise_over_5_days`,
    `oc:listing_window_outside_default`, `oc:no_section`, `oc:row_no_id`,
    `oc:live_hook_unpaired`, `oc:live_magnet_unpaired`, `oc:coverage_gap`,
    `oc:pair_no_level`.
`oc:row_removed` is computed outside `build()` by the CLI (it needs the
previously committed file to know what "removed" means) and is always an
error there.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

# --------------------------------------------------------------------- names

SCHEMA = 1
SHEET_ID = '1wXhVf7yY5whP6cWdYVqyMYGA09vVfwzip6xINK9RON8'
RANGES = {
    'hooks': "'Hooks'!A1:Z300",
    'magnets': "'Lead magnets'!A1:Z300",
    'matrix': "'Hook x magnet'!A1:AZ300",
    'assets': "'Follow-up assets'!A1:Z100",
}
# Tabs the code never reads, named for the humans ("Start here" table):
# `How it works`, `Interested replies`.

# 'Email 1 by pair' (Luka's ruling 2026-10-30): email 1 is written ONCE per
# hook x magnet pair, by Luka, and code changes nothing but the slots. The
# tab is read by `read_sheet` and validated by `build`, but it is NOT in
# `RANGES`: `RANGES` stays the four frozen tabs (CONTEXT.md §3.4) because
# test fakes and fixture files key their rows by it. A client that has no
# such range (it raises KeyError: a test fake, a fixture made before the
# tab) leaves `pair_emails` out of the raw dict, and the config then has no
# pair emails, exactly like an old export. Any other read error propagates.
PAIR_EMAILS_TAB = 'Email 1 by pair'
OPTIONAL_RANGES = {'pair_emails': "'Email 1 by pair'!A1:Z300"}
# Header row: Hook | Magnet | Subject | Email 1 | Notes (Notes is free text,
# never read). Matched by name like every other tab.
PAIR_EMAILS_FIELDS = {'hook': 'hook', 'magnet': 'magnet', 'subject': 'subject', 'body': 'email 1'}
# The only {{slots}} a pair email may hold; code fills each one (email1.py).
PAIR_SLOTS = ('first_name', 'company', 'listing_name', 'listing_age', 'hiring_role')

YAML_PATH = 'context/strategy/outreach-copy.yaml'
CONTRACT_DOC = 'context/strategy/outreach-copy-contract.md'
S3_LATEST = 'outreach-copy/latest.yaml'

# Email 1's fixed frame: greeting, the hook, the magnet copy, sign-off. Hook
# and magnet are SEPARATE paragraphs (Luka 2026-10-28, wave 4a: his TEST
# copy is multi-paragraph, so the magnet can no longer ride on the end of
# the hook's last line). Part of the version canon: a change here changes
# every export's `version`, and `stale_reason` reports a committed export
# whose frame differs from this constant as stale until it is re-exported.
EMAIL_1_FRAME = 'Hi {{first_name}},\n\n{{hook}}\n\n{{magnet}}\n\nBest,\nLuka'

MAGNET_PLACEHOLDERS = frozenset({'first_name', 'company', 'listing_name'})
SUBJECT_PLACEHOLDERS = frozenset({'first_name', 'company'})
# "aliases firstName/firstname->first_name, companyName/company_name->company"
# (CONTEXT.md §3.1). Case-sensitive on purpose: these four spellings are the
# ones actually seen in sheet copy; anything else that isn't already
# canonical is `oc:placeholder_unknown`.
_PLACEHOLDER_ALIASES = {
    'firstName': 'first_name', 'firstname': 'first_name',
    'companyName': 'company', 'company_name': 'company',
}

SIGNALS = ('none', 'listing', 'hiring')
LEVELS = ('L4', 'L3', 'L2', 'L1')
SECTION_LABELS = ('SALES', 'PODCAST', 'CONTENT', 'ADVICE')
EXPORTED = ('sales',)

# Row-limit guard: a tab whose fetched rows reach the configured RANGES
# height might have more rows truncated beyond it (`oc:range_full`).
_RANGE_ROW_LIMIT = {'hooks': 300, 'magnets': 300, 'matrix': 300, 'assets': 100, 'pair_emails': 300}

# Id formats: hook ids are `^H\d+$`, magnet and follow-up-asset ids are
# `^\d+$`. **Magnet ids alone also accept one optional leading 'M'/'m'**
# (Luka renamed the sheet's TEST magnets 90-93 to M90-M93, 2026-10-28):
# `_normalize_magnet_id` strips it at parse time, so 'M92' and '92' both
# become the magnet id '92' everywhere downstream (the exported YAML, the
# Hook x magnet matrix, pick/send vars, Attio `_magnet_id`, Reply context
# lookups). Hook ids and asset ids take no such prefix.
_ID_RE = {'hooks': re.compile(r'^H\d+$'), 'magnets': re.compile(r'^\d+$'), 'assets': re.compile(r'^\d+$')}
_MAGNET_ID_INPUT_RE = re.compile(r'^[Mm]?(\d+)$')


def _normalize_magnet_id(raw: str) -> str:
    """Strip an optional leading 'M'/'m' from a magnet id as read off the
    sheet ('M92' -> '92', '92' -> '92'). Returns `raw` unchanged when it
    doesn't match this shape at all (blank, 'M', 'MX1', ...), so
    `oc:id_bad` still reports the exact bad text the sheet held, against
    `_ID_RE['magnets']` same as before."""
    m = _MAGNET_ID_INPUT_RE.match(raw)
    return m.group(1) if m else raw


# Normalised header -> field, per tab. Matching is by NAME (never position):
# lowercase, drop any "(...)", collapse whitespace/underscore/hyphen, strip
# (the same rule as `tools/planner/sheet.py:_norm_header`, plus the
# paren-drop CONTEXT.md §3.2 adds). Values here are already normalised.
HOOKS_FIELDS = {
    'id': '#', 'name': 'hook', 'subject': 'subject', 'approach': 'approach', 'status': 'status',
    'signal_text': 'signal research must find', 'levels': 'levels', 'criteria_text': 'criteria',
    'how_to_write': 'how to write it', 'example': 'example', 'reply_notes': 'reply notes', 'signal': 'signal',
}
MAGNETS_FIELDS = {
    'id': '#', 'name': 'lead magnet', 'status': 'status', 'what_they_get': 'what they get', 'copy': 'copy',
    'email_2': 'email 2', 'email_3': 'email 3', 'reply_context': 'reply context', 'levels': 'levels',
    'criteria_text': 'criteria',
}
ASSETS_FIELDS = {
    'id': '#', 'name': 'follow up asset', 'what': 'what it is', 'when': 'when we send it',
    'who': "who it's for", 'status': 'status', 'link': 'link',
}
# Columns on the live tabs that exist but are never read (kept here only so
# a human can see the whole header at a glance; absence never errors).
IGNORED_HEADERS = {
    'hooks': ('evidence', 'luka call'),
    'magnets': ("who it's for", 'criteria', 'their effort', 'people reached', 'interested', 'interest rate',
                'evidence', 'source', 'luka call', 'old copy'),
    'assets': ('evidence', 'source', 'luka call'),
}

_ASSET_REF_RE = re.compile(r'\[asset\s+(\d+)\]', re.IGNORECASE)
_PLACEHOLDER_RE = re.compile(r'\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}')
_SAYS_AI_RE = re.compile(r'(?i)\b(ai|a\.i\.)\b')
_EM_EN_DASH_RE = re.compile('[—–]')
_PROMISE_OVER_5_DAYS_RE = re.compile(r'\b([6-9]|[1-9]\d)[- ]?days?\b|\bweeks?\b', re.IGNORECASE)
_EMAIL_END_RE = re.compile(r'[.?!]\s*$')

# CRLF, lone CR, U+2028 (LINE SEPARATOR), U+2029 (PARAGRAPH SEPARATOR) and
# U+0085 (NEL): every cell is read through `_cell`, which folds all of
# these to a plain `\n` before anything else ever sees the text
# (CONTEXT.md §3.3 "Normalisation at export").
_LINE_BREAK_RE = re.compile('\r\n|\r|[  \u0085]')


# ------------------------------------------------------------------- errors

class ConfigError(Exception):
    """Every way `load`/`loads`/`require_fresh` refuse to hand back a
    config. `code` is one of: config:missing, config:unparseable,
    config:tampered, config:schema, config:invalid, config:stale,
    config:sheet_unreadable, config:missing_value."""

    def __init__(self, code: str, detail: str = ''):
        self.code = code
        self.detail = detail
        super().__init__(f'{code}: {detail}' if detail else code)


# ---------------------------------------------------------------- dataclasses

@dataclass(frozen=True)
class Hook:
    id: str
    name: str
    approach: str
    status: str
    subject: str
    signal: str
    signal_text: str
    levels: tuple
    criteria: dict
    criteria_text: str
    how_to_write: str
    example: str
    reply_notes: str

    @property
    def live(self) -> bool:
        return self.status == 'live'


@dataclass(frozen=True)
class Magnet:
    id: str
    name: str
    approach: str
    status: str
    what_they_get: str
    copy: str
    email_2: str
    email_3: str
    reply_context: str
    levels: tuple
    criteria: dict
    criteria_text: str
    placeholders: tuple
    assets: tuple = ()

    @property
    def live(self) -> bool:
        return self.status == 'live'


@dataclass(frozen=True)
class Asset:
    id: str
    name: str
    approach: str
    status: str
    what: str
    when: str
    who: str
    link: str

    @property
    def live(self) -> bool:
        return self.status == 'live'


@dataclass(frozen=True)
class Pair:
    hook_id: str
    magnet_id: str
    levels: tuple
    always: bool

    @property
    def key(self) -> str:
        return f'{self.hook_id}x{self.magnet_id}'


@dataclass(frozen=True)
class Problem:
    severity: str   # 'error' | 'warning'
    code: str       # 'oc:...'
    tab: str
    row: int | None
    column: str | None
    message: str

    def __str__(self) -> str:
        where = self.tab
        if self.row:
            where += f' row {self.row}'
        if self.column:
            where += f' [{self.column}]'
        return f'{self.severity.upper()} {self.code} {where}: {self.message}'


@dataclass(frozen=True)
class OutreachCopy:
    version: str
    exported_at: str
    fingerprint: str
    email_1_frame: str
    hooks: dict            # id -> Hook, sales rows, any status
    magnets: dict          # id -> Magnet, sales rows, any status
    assets: dict           # id -> Asset, sales rows, any status
    ticks: frozenset       # frozenset[(hook_id, magnet_id)], sales x sales only
    warnings: tuple = ()
    # (hook_id, magnet_id) -> {'subject', 'body'}: Luka's email 1 for that
    # pair, from 'Email 1 by pair'. Empty on an export made before the tab.
    pair_emails: dict = field(default_factory=dict)

    def pair_email(self, hook_id: str, magnet_id: str) -> dict | None:
        return self.pair_emails.get((hook_id, magnet_id))

    def hook(self, hook_id: str) -> Hook | None:
        return self.hooks.get(hook_id)

    def magnet(self, magnet_id: str) -> Magnet | None:
        return self.magnets.get(magnet_id)

    def asset(self, asset_id: str) -> Asset | None:
        return self.assets.get(asset_id)

    def live_pairs(self, level: str | None = None) -> list:
        out = []
        for hook_id, magnet_id in self.ticks:
            hook, magnet = self.hooks.get(hook_id), self.magnets.get(magnet_id)
            if hook is None or magnet is None or not hook.live or not magnet.live:
                continue
            shared = tuple(l for l in LEVELS if l in hook.levels and l in magnet.levels)
            if not shared:
                continue
            if level is not None and level not in shared:
                continue
            always = (hook.signal == 'none' and not hook.criteria
                      and set(magnet.placeholders) <= {'first_name', 'company'} and not magnet.criteria)
            out.append(Pair(hook_id=hook_id, magnet_id=magnet_id, levels=shared, always=always))
        out.sort(key=lambda p: (_id_num(p.hook_id), _id_num(p.magnet_id)))
        return out

    def coverage(self) -> dict:
        out = {lvl: {'always': [], 'with_facts': []} for lvl in LEVELS}
        for pair in self.live_pairs():
            for lvl in pair.levels:
                out[lvl]['always' if pair.always else 'with_facts'].append(pair.key)
        return out

    def live_signals(self) -> set:
        signals = set()
        for pair in self.live_pairs():
            signals.add(self.hooks[pair.hook_id].signal)
        return signals

    def live_assets(self) -> list:
        return sorted((a for a in self.assets.values() if a.live), key=lambda a: _id_num(a.id))


# ------------------------------------------------------------------ helpers

def _norm_header(text) -> str:
    """lowercase; drop any `(...)`; collapse whitespace/`_`/`-` runs to one
    space; strip. Same rule as `tools/planner/sheet.py:_norm_header` (:419)
    plus the paren-drop CONTEXT.md §3.2 adds."""
    s = str(text or '').strip().lower()
    s = re.sub(r'\([^)]*\)', '', s)
    s = re.sub(r'[\s_\-]+', ' ', s)
    return s.strip()


def _id_num(id_str: str) -> int:
    m = re.search(r'\d+', str(id_str or ''))
    return int(m.group()) if m else -1


def _normalize_cell_text(value) -> str:
    """Export-time cell normalisation (CONTEXT.md §3.3 "Normalisation at
    export"): CRLF/CR/U+2028/U+2029/U+0085 all become `\\n`; every line is
    right-stripped; leading and trailing blank lines are dropped. Applied
    once, at the single place every cell is read (`_cell`), so ids, names,
    statuses and every multi-line prose field all see the same `\\n`-only
    text."""
    text = '' if value is None else str(value)
    text = _LINE_BREAK_RE.sub('\n', text)
    lines = [ln.rstrip() for ln in text.split('\n')]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return '\n'.join(lines)


def _cell(row, idx):
    raw = row[idx] if 0 <= idx < len(row) else ''
    return _normalize_cell_text(raw)


def _line_break_inside_paragraph(text: str) -> bool:
    """True when two non-blank lines sit next to each other: a single line
    break inside a paragraph (usually a paste artifact). Paragraphs split
    by a blank line are fine: a magnet's copy is its own paragraph block in
    `EMAIL_1_FRAME`, and Luka's copy can run to several paragraphs
    (`oc:copy_multiline`, wave 4a). `text` is already `_cell`-normalised."""
    lines = (text or '').split('\n')
    return any(a and b for a, b in zip(lines, lines[1:]))


def _rewrite_alias_placeholders(text: str) -> str:
    """Alias placeholder spellings (`{{firstName}}`, `{{companyName}}`, ...)
    are rewritten to their canonical name in the exported text itself
    (CONTEXT.md §3.3), not only when `placeholders()`/`fill()` happen to
    canonicalise them on the fly. Applied to Hooks `subject` and Lead
    magnets `copy`/`email_2`/`email_3` — the fields a writer or the reply
    agent ever read verbatim."""
    def _sub(m):
        canon = _PLACEHOLDER_ALIASES.get(m.group(1), m.group(1))
        return '{{' + canon + '}}'
    return _PLACEHOLDER_RE.sub(_sub, text or '')


def _col_letter(index: int) -> str:
    """0-based column index -> spreadsheet column letters (`0` -> `'A'`)."""
    letters = ''
    n = index + 1
    while n > 0:
        n, r = divmod(n - 1, 26)
        letters = chr(65 + r) + letters
    return letters


def _header_positions(header_row) -> dict:
    positions: dict[str, list[int]] = {}
    for i, cell in enumerate(header_row or []):
        key = _norm_header(cell)
        if key:
            positions.setdefault(key, []).append(i)
    return positions


def _find_header_row(rows) -> int:
    for i, row in enumerate(rows):
        if str(_cell(row, 0) or '').strip() == '#':
            return i
    raise ValueError('no header row (column A "#") found')


def _resolve_columns(tab_label: str, header_row, wanted: dict) -> tuple[dict, list]:
    """`{field: 0-based column index}`, plus Problems for a wanted header
    that is missing or repeated (always an error: the tab can't be read)."""
    positions = _header_positions(header_row)
    columns, problems = {}, []
    for field_name, norm_text in wanted.items():
        hits = positions.get(norm_text, [])
        if not hits:
            problems.append(Problem('error', 'oc:header_missing', tab_label, 1, None,
                                     f'missing required column (normalises to {norm_text!r})'))
        elif len(hits) > 1:
            problems.append(Problem('error', 'oc:header_repeated', tab_label, 1, None,
                                     f'column {norm_text!r} appears {len(hits)} times'))
        else:
            columns[field_name] = hits[0]
    return columns, problems


def _level_tokens(text: str) -> list:
    """The raw, uppercased tokens a Levels cell holds, split on `,`/`/`,
    before any filtering against `LEVELS` — so a caller can tell a known
    level apart from garbage (`oc:levels_bad`), which `_parse_levels` alone
    can't: it silently drops anything not already in `LEVELS`."""
    return [t.strip().upper() for t in re.split(r'[,/]', text or '') if t.strip()]


def _parse_levels(text: str) -> tuple:
    tokens = set(_level_tokens(text))
    return tuple(l for l in LEVELS if l in tokens)


# --------------------------------------------------------------- criteria

def parse_criteria(text: str) -> dict:
    """Returns exactly `{'listing_days': [min, max], 'posted_within_days': n,
    'title_has': [...], 'title_not': [...]}`, only the keys present. Raises
    `ValueError` (never a `Problem` itself — the caller turns that into
    `oc:criteria_bad` at the row's severity) on anything that doesn't fit
    the grammar."""
    text = (text or '').strip()
    if not text:
        return {}
    result: dict = {}
    for raw_line in re.split(r'[;\n]+', text):
        line = raw_line.strip()
        if not line:
            continue
        if ':' not in line:
            raise ValueError(f'bad criteria line (want "key: value"): {line!r}')
        key, _, val = line.partition(':')
        key, val = key.strip().lower(), val.strip()
        if key == 'listing_days':
            m = re.fullmatch(r'(\d+)\s*-\s*(\d+)', val)
            if not m:
                raise ValueError(f'bad listing_days value: {val!r}')
            lo, hi = int(m.group(1)), int(m.group(2))
            if not (1 <= lo <= hi <= 365):
                raise ValueError(f'listing_days out of range 1-365: {val!r}')
            result['listing_days'] = [lo, hi]
        elif key == 'posted_within_days':
            if not re.fullmatch(r'\d+', val):
                raise ValueError(f'bad posted_within_days value: {val!r}')
            n = int(val)
            if not (1 <= n <= 90):
                raise ValueError(f'posted_within_days out of range 1-90: {val!r}')
            result['posted_within_days'] = n
        elif key in ('title_has', 'title_not'):
            items = [x.strip().lower() for x in val.split(',') if x.strip()]
            if not items:
                raise ValueError(f'{key} needs at least one value: {val!r}')
            result[key] = items
        else:
            raise ValueError(f'unknown criteria key: {key!r}')
    return result


def validate_criteria(signal_or_none, c: dict, *, magnet: bool) -> list:
    """Plain message strings (never severities — the caller wraps each one
    into a `Problem` at the row's live/idea severity). `signal_or_none` is
    `None` for a magnet's own `listing_days` criterion."""
    problems = []
    if magnet:
        extra = set(c) - {'listing_days'}
        if extra:
            problems.append(f"only listing_days is allowed on a magnet's criteria (found {sorted(extra)})")
        return problems
    if signal_or_none == 'none':
        if c:
            problems.append('hooks with signal none must have no criteria keys')
    elif signal_or_none == 'listing':
        if 'listing_days' not in c:
            problems.append('listing_days is required for a listing-signal hook')
        extra = set(c) - {'listing_days'}
        if extra:
            problems.append(f'only listing_days is allowed on a listing-signal hook (found {sorted(extra)})')
    elif signal_or_none == 'hiring':
        missing = {'posted_within_days', 'title_has'} - set(c)
        if missing:
            problems.append(f'{sorted(missing)} required for a hiring-signal hook')
        extra = set(c) - {'posted_within_days', 'title_has', 'title_not'}
        if extra:
            problems.append(f'unexpected key(s) for a hiring-signal hook: {sorted(extra)}')
    return problems


# ----------------------------------------------------------- placeholders

def placeholders(text: str) -> list:
    out: list = []
    for m in _PLACEHOLDER_RE.finditer(text or ''):
        canon = _PLACEHOLDER_ALIASES.get(m.group(1), m.group(1))
        if canon not in out:
            out.append(canon)
    return out


def fill(text: str, values: dict) -> str:
    """Strict: any `{{x}}` whose canonical name is missing or blank in
    `values` raises `config:missing_value`."""
    def _sub(m):
        raw = m.group(1)
        canon = _PLACEHOLDER_ALIASES.get(raw, raw)
        if canon not in values or values[canon] in (None, ''):
            raise ConfigError('config:missing_value', f'{{{{{raw}}}}} missing or blank')
        return str(values[canon])
    return _PLACEHOLDER_RE.sub(_sub, text or '')


def _placeholder_problems(tab, row_num, column, text, allowed, live) -> list:
    problems = []
    # syntax: any stray `{{`/`}}` left after removing every well-formed match
    stripped = _PLACEHOLDER_RE.sub('', text or '')
    if '{{' in stripped or '}}' in stripped:
        problems.append(Problem('error' if live else 'warning', 'oc:placeholder_syntax', tab, row_num, column,
                                 'stray { or } outside a {{placeholder}}'))
    for raw in set(re.findall(r'\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}', text or '')):
        canon = _PLACEHOLDER_ALIASES.get(raw, raw)
        if canon not in allowed:
            problems.append(Problem('error' if live else 'warning', 'oc:placeholder_unknown', tab, row_num, column,
                                     f'{{{{{raw}}}}} is not one of {sorted(allowed)}'))
    return problems


# --------------------------------------------------------------- row parsing

def _iter_rows(tab_label, rows, header_idx, approach_header_idx=None):
    """Yields `(row_index, raw_row, approach)` for every real data row below
    the header, tracking the current SALES/PODCAST/CONTENT/ADVICE section
    (a section row may appear twice — Luka's block, then the loop's TEST
    block under a second `SALES` row; every row after it takes that
    section, by design, `oc:row_removed`-safe). Guidance rows above the
    first section (today: magnet #15 "HOW WE ASK") are never exported, but
    each one gives the warning `oc:no_section` (so a guidance row that's
    accidentally left dangling above a missing section row doesn't vanish
    with zero trace). A data row with a blank id is `oc:row_no_id` and is
    skipped. A fully blank row is skipped with no problem at all."""
    section = None
    for r in range(header_idx + 1, len(rows)):
        row = rows[r]
        col_a = str(_cell(row, 0) or '').strip()
        col_b = str(_cell(row, 1) or '').strip()
        if col_a == '' and col_b.upper() in SECTION_LABELS:
            section = col_b.lower()
            continue
        if not any(str(c or '').strip() for c in row):
            continue
        if section is None:
            yield r, row, None, Problem('warning', 'oc:no_section', tab_label, r + 1, 'A',
                                         'row above the first section row is guidance only and is never exported')
            continue
        if col_a == '':
            yield r, row, section, Problem('warning', 'oc:row_no_id', tab_label, r + 1, 'A', 'row has no id')
            continue
        yield r, row, section, None


def _parse_hooks(rows):
    problems: list = []
    if not rows:
        return [], [Problem('error', 'oc:tab_unreadable', 'Hooks', None, None, 'tab is empty')]
    try:
        header_idx = _find_header_row(rows)
    except ValueError as e:
        return [], [Problem('error', 'oc:tab_unreadable', 'Hooks', None, None, str(e))]
    if len(rows) >= _RANGE_ROW_LIMIT['hooks']:
        problems.append(Problem('error', 'oc:range_full', 'Hooks', None, None,
                                 f'{len(rows)} rows at or beyond the configured range; widen RANGES'))
    cols, head_problems = _resolve_columns('Hooks', rows[header_idx], HOOKS_FIELDS)
    problems += head_problems
    if head_problems:
        return [], problems

    out = []
    seen_ids: dict[str, int] = {}
    for r, row, approach, warn in _iter_rows('Hooks', rows, header_idx):
        if warn:
            problems.append(warn)
            continue
        hook_id = str(_cell(row, cols['id'])).strip()
        name = str(_cell(row, cols['name'])).strip()
        status_raw = str(_cell(row, cols['status'])).strip().lower()
        status = status_raw if status_raw in ('idea', 'live', 'dropped') else status_raw
        # Content rules (subject, copy, signal, criteria, ...) are a SALES
        # thing: podcast/content/advice rows keep today's live copy
        # untouched (F2 "no change"), so they never trip `oc:says_ai` etc.
        # just because Luka's existing podcast copy happens to say "AI".
        # Structural checks (id, status, approach) still run on every row,
        # since the matrix cross-references ids across every approach.
        sales = approach == 'sales'
        live = sales and status == 'live'
        sev = 'error' if live else 'warning'

        if not _ID_RE['hooks'].match(hook_id):
            problems.append(Problem(sev, 'oc:id_bad', 'Hooks', r + 1, 'A', f'bad hook id: {hook_id!r}'))
        if hook_id in seen_ids:
            dup_live = live or (out[seen_ids[hook_id]].live if seen_ids[hook_id] < len(out) else False)
            problems.append(Problem('error' if dup_live else 'warning', 'oc:id_duplicate', 'Hooks', r + 1, 'A',
                                     f'hook id {hook_id!r} already used'))
        else:
            seen_ids[hook_id] = len(out)

        if status_raw not in ('idea', 'live', 'dropped'):
            problems.append(Problem(sev, 'oc:status_bad', 'Hooks', r + 1, 'Status', f'bad status: {status_raw!r}'))

        approach_cell = str(_cell(row, cols['approach'])).strip().lower()
        if approach_cell and approach_cell != approach:
            problems.append(Problem(sev, 'oc:approach_bad', 'Hooks', r + 1, 'Approach',
                                     f'cell says {approach_cell!r}, section is {approach!r}'))

        subject = _rewrite_alias_placeholders(str(_cell(row, cols['subject'])).strip())
        if sales and not subject:
            problems.append(Problem(sev, 'oc:subject_missing', 'Hooks', r + 1, 'Subject', 'required on a Live row'))
        if sales and subject:
            problems += _placeholder_problems('Hooks', r + 1, 'Subject', subject, SUBJECT_PLACEHOLDERS, live)
            if re.search(r'\{\{\s*listing_name\s*\}\}', subject, re.IGNORECASE) or 'listing_name' in placeholders(subject):
                problems.append(Problem(sev, 'oc:subject_placeholder', 'Hooks', r + 1, 'Subject',
                                         'subject must never name the listing'))
            if _SAYS_AI_RE.search(subject):
                # 2026-10-28: the sheet's own words win (M92 ruling); the
                # writer never adds "ai" itself, so this is always a warning,
                # never an error, even on a Live row.
                problems.append(Problem('warning', 'oc:says_ai', 'Hooks', r + 1, 'Subject', 'subject says "ai"'))
            if _EM_EN_DASH_RE.search(subject):
                problems.append(Problem(sev, 'oc:em_dash', 'Hooks', r + 1, 'Subject', 'em or en dash in subject'))

        levels_text = str(_cell(row, cols['levels']))
        levels = _parse_levels(levels_text)
        if sales and not levels:
            problems.append(Problem(sev, 'oc:levels_bad', 'Hooks', r + 1, 'Levels', 'non-empty required on a Live row'))
        bad_level_tokens = [t for t in _level_tokens(levels_text) if t not in LEVELS]
        if sales and bad_level_tokens:
            problems.append(Problem(sev, 'oc:levels_bad', 'Hooks', r + 1, 'Levels',
                                     f'unknown level token(s), must be in {LEVELS}: {bad_level_tokens}'))

        signal_text = str(_cell(row, cols['signal_text'])).strip()
        signal_raw = str(_cell(row, cols['signal'])).strip().lower()
        if live and signal_raw not in SIGNALS:
            problems.append(Problem('error', 'oc:signal_bad', 'Hooks', r + 1, 'Signal', f'bad or blank signal: {signal_raw!r}'))
        elif sales and signal_raw and signal_raw not in SIGNALS:
            problems.append(Problem('warning', 'oc:signal_bad', 'Hooks', r + 1, 'Signal', f'bad signal: {signal_raw!r}'))
        signal = signal_raw if signal_raw in SIGNALS else 'none'

        criteria_text = str(_cell(row, cols['criteria_text'])).strip()
        try:
            criteria = parse_criteria(criteria_text)
            if sales:
                for msg in validate_criteria(signal, criteria, magnet=False):
                    problems.append(Problem(sev, 'oc:criteria_bad', 'Hooks', r + 1, 'Criteria', msg))
        except ValueError as e:
            if sales:
                problems.append(Problem(sev, 'oc:criteria_bad', 'Hooks', r + 1, 'Criteria', str(e)))
            criteria = {}

        how_to_write = str(_cell(row, cols['how_to_write'])).strip()
        if sales and not how_to_write:
            problems.append(Problem(sev, 'oc:copy_missing', 'Hooks', r + 1, 'How to write it', 'required on a Live row'))

        example = str(_cell(row, cols['example'])).strip()
        reply_notes = str(_cell(row, cols['reply_notes'])).strip()
        if sales and live and not reply_notes:
            problems.append(Problem('warning', 'oc:reply_notes_blank', 'Hooks', r + 1, 'Reply notes', 'blank on a Live row'))

        out.append(Hook(id=hook_id, name=name, approach=approach, status=status, subject=subject, signal=signal,
                         signal_text=signal_text, levels=levels, criteria=criteria, criteria_text=criteria_text,
                         how_to_write=how_to_write, example=example, reply_notes=reply_notes))
    return out, problems


def _parse_magnets(rows):
    problems: list = []
    if not rows:
        return [], [Problem('error', 'oc:tab_unreadable', 'Lead magnets', None, None, 'tab is empty')]
    try:
        header_idx = _find_header_row(rows)
    except ValueError as e:
        return [], [Problem('error', 'oc:tab_unreadable', 'Lead magnets', None, None, str(e))]
    if len(rows) >= _RANGE_ROW_LIMIT['magnets']:
        problems.append(Problem('error', 'oc:range_full', 'Lead magnets', None, None,
                                 f'{len(rows)} rows at or beyond the configured range; widen RANGES'))
    cols, head_problems = _resolve_columns('Lead magnets', rows[header_idx], MAGNETS_FIELDS)
    problems += head_problems
    if head_problems:
        return [], problems

    out = []
    seen_ids: dict[str, int] = {}
    for r, row, approach, warn in _iter_rows('Lead magnets', rows, header_idx):
        if warn:
            problems.append(warn)
            continue
        magnet_id = _normalize_magnet_id(str(_cell(row, cols['id'])).strip())
        name = str(_cell(row, cols['name'])).strip()
        status_raw = str(_cell(row, cols['status'])).strip().lower()
        status = status_raw
        sales = approach == 'sales'
        live = sales and status == 'live'
        sev = 'error' if live else 'warning'

        if not _ID_RE['magnets'].match(magnet_id):
            problems.append(Problem(sev, 'oc:id_bad', 'Lead magnets', r + 1, 'A', f'bad magnet id: {magnet_id!r}'))
        if magnet_id in seen_ids:
            dup_live = live or (out[seen_ids[magnet_id]].live if seen_ids[magnet_id] < len(out) else False)
            problems.append(Problem('error' if dup_live else 'warning', 'oc:id_duplicate', 'Lead magnets', r + 1, 'A',
                                     f'magnet id {magnet_id!r} already used'))
        else:
            seen_ids[magnet_id] = len(out)

        if status_raw not in ('idea', 'live', 'dropped'):
            problems.append(Problem(sev, 'oc:status_bad', 'Lead magnets', r + 1, 'Status', f'bad status: {status_raw!r}'))

        what_they_get = str(_cell(row, cols['what_they_get'])).strip()
        copy = _rewrite_alias_placeholders(str(_cell(row, cols['copy'])).strip())
        if sales and not copy:
            problems.append(Problem(sev, 'oc:copy_missing', 'Lead magnets', r + 1, 'Copy', 'required on a Live row'))
        if sales and _line_break_inside_paragraph(copy):
            problems.append(Problem(sev, 'oc:copy_multiline', 'Lead magnets', r + 1, 'Copy',
                                     'line break inside a paragraph: put a blank line between paragraphs, '
                                     'or join the lines'))
        if sales and copy:
            if _SAYS_AI_RE.search(copy):
                # 2026-10-28: the sheet's own words win (M92 ruling); the
                # writer never adds "ai" itself, so this is always a warning,
                # never an error, even on a Live row.
                problems.append(Problem('warning', 'oc:says_ai', 'Lead magnets', r + 1, 'Copy', 'copy says "ai"'))
            if _EM_EN_DASH_RE.search(copy):
                problems.append(Problem(sev, 'oc:em_dash', 'Lead magnets', r + 1, 'Copy', 'em or en dash in copy'))

        email_2 = _rewrite_alias_placeholders(str(_cell(row, cols['email_2'])).strip())
        email_3 = _rewrite_alias_placeholders(str(_cell(row, cols['email_3'])).strip())
        for label, text in (('Email 2', email_2), ('Email 3', email_3)):
            if sales and not text:
                problems.append(Problem(sev, 'oc:email_missing', 'Lead magnets', r + 1, label, 'required on a Live row'))
                continue
            if sales and text:
                if len(text) < 40 or not _EMAIL_END_RE.search(text):
                    problems.append(Problem(sev, 'oc:email_looks_like_note', 'Lead magnets', r + 1, label,
                                             'under 40 chars or does not end in . ? or !'))
                if _EM_EN_DASH_RE.search(text):
                    problems.append(Problem(sev, 'oc:em_dash', 'Lead magnets', r + 1, label, 'em or en dash'))

        reply_context = str(_cell(row, cols['reply_context'])).strip()
        if sales and not reply_context:
            problems.append(Problem(sev, 'oc:reply_context_missing', 'Lead magnets', r + 1, 'Reply context',
                                     'required on a Live row'))

        levels_text = str(_cell(row, cols['levels']))
        levels = _parse_levels(levels_text)
        if sales and not levels:
            problems.append(Problem(sev, 'oc:levels_bad', 'Lead magnets', r + 1, 'Levels',
                                     'non-empty required on a Live row'))
        bad_level_tokens = [t for t in _level_tokens(levels_text) if t not in LEVELS]
        if sales and bad_level_tokens:
            problems.append(Problem(sev, 'oc:levels_bad', 'Lead magnets', r + 1, 'Levels',
                                     f'unknown level token(s), must be in {LEVELS}: {bad_level_tokens}'))

        criteria_text = str(_cell(row, cols['criteria_text'])).strip()
        try:
            criteria = parse_criteria(criteria_text)
            if sales:
                for msg in validate_criteria(None, criteria, magnet=True):
                    problems.append(Problem(sev, 'oc:criteria_bad', 'Lead magnets', r + 1, 'Criteria', msg))
        except ValueError as e:
            if sales:
                problems.append(Problem(sev, 'oc:criteria_bad', 'Lead magnets', r + 1, 'Criteria', str(e)))
            criteria = {}

        combined_text = ' '.join((copy, email_2, email_3))
        phs = tuple(placeholders(combined_text))
        bad_phs = [p for p in phs if p not in MAGNET_PLACEHOLDERS]
        if sales and bad_phs:
            problems.append(Problem(sev, 'oc:placeholder_unknown', 'Lead magnets', r + 1, 'Copy',
                                     f'{bad_phs} not in {sorted(MAGNET_PLACEHOLDERS)}'))
        if sales:
            for label, text in (('Copy', copy), ('Email 2', email_2), ('Email 3', email_3)):
                problems += [p for p in _placeholder_problems('Lead magnets', r + 1, label, text, MAGNET_PLACEHOLDERS, live)
                             if p.code == 'oc:placeholder_syntax']
        placeholders_tuple = tuple(p for p in phs if p in MAGNET_PLACEHOLDERS)

        asset_ids = tuple(dict.fromkeys(m.group(1) for m in _ASSET_REF_RE.finditer(reply_context)))

        out.append(Magnet(id=magnet_id, name=name, approach=approach, status=status, what_they_get=what_they_get,
                           copy=copy, email_2=email_2, email_3=email_3, reply_context=reply_context, levels=levels,
                           criteria=criteria, criteria_text=criteria_text, placeholders=placeholders_tuple,
                           assets=asset_ids))
    return out, problems


def _parse_assets(rows):
    problems: list = []
    if not rows:
        return [], [Problem('error', 'oc:tab_unreadable', 'Follow-up assets', None, None, 'tab is empty')]
    try:
        header_idx = _find_header_row(rows)
    except ValueError as e:
        return [], [Problem('error', 'oc:tab_unreadable', 'Follow-up assets', None, None, str(e))]
    if len(rows) >= _RANGE_ROW_LIMIT['assets']:
        problems.append(Problem('error', 'oc:range_full', 'Follow-up assets', None, None,
                                 f'{len(rows)} rows at or beyond the configured range; widen RANGES'))
    cols, head_problems = _resolve_columns('Follow-up assets', rows[header_idx], ASSETS_FIELDS)
    problems += head_problems
    if head_problems:
        return [], problems

    out = []
    seen_ids: dict[str, int] = {}
    for r, row, approach, warn in _iter_rows('Follow-up assets', rows, header_idx):
        if warn:
            problems.append(warn)
            continue
        asset_id = str(_cell(row, cols['id'])).strip()
        name = str(_cell(row, cols['name'])).strip()
        status_raw = str(_cell(row, cols['status'])).strip().lower()
        live = status_raw == 'live'
        sev = 'error' if live else 'warning'

        if not _ID_RE['assets'].match(asset_id):
            problems.append(Problem(sev, 'oc:id_bad', 'Follow-up assets', r + 1, 'A', f'bad asset id: {asset_id!r}'))
        if asset_id in seen_ids:
            dup_live = live or (out[seen_ids[asset_id]].live if seen_ids[asset_id] < len(out) else False)
            problems.append(Problem('error' if dup_live else 'warning', 'oc:id_duplicate', 'Follow-up assets',
                                     r + 1, 'A', f'asset id {asset_id!r} already used'))
        else:
            seen_ids[asset_id] = len(out)

        # Assets alone may carry a free-text status ("Only after a pilot"):
        # outside idea/live/dropped it is `oc:asset_status_unknown`, a
        # warning only, never promoted to an error, and the row is still
        # usable. There is no `oc:status_bad` for this tab.
        if status_raw not in ('idea', 'live', 'dropped'):
            problems.append(Problem('warning', 'oc:asset_status_unknown', 'Follow-up assets', r + 1, 'Status',
                                     f'status outside idea/live/dropped: {status_raw!r}'))

        what = str(_cell(row, cols['what'])).strip()
        when = str(_cell(row, cols['when'])).strip()
        who = str(_cell(row, cols['who'])).strip()
        link = str(_cell(row, cols['link'])).strip()

        out.append(Asset(id=asset_id, name=name, approach=approach, status=status_raw, what=what, when=when,
                          who=who, link=link))
    return out, problems


def _parse_matrix(rows, hooks_by_id: dict, magnets_by_id: dict):
    problems: list = []
    if not rows:
        return frozenset(), [Problem('error', 'oc:tab_unreadable', 'Hook x magnet', None, None, 'tab is empty')]
    try:
        header_idx = _find_header_row(rows)
    except ValueError as e:
        return frozenset(), [Problem('error', 'oc:tab_unreadable', 'Hook x magnet', None, None, str(e))]
    if len(rows) >= _RANGE_ROW_LIMIT['matrix']:
        problems.append(Problem('error', 'oc:range_full', 'Hook x magnet', None, None,
                                 f'{len(rows)} rows at or beyond the configured range; widen RANGES'))
    header = rows[header_idx]
    approach_row = rows[header_idx - 1] if header_idx > 0 else []

    # Row 1 writes each section label ONCE, above the section's first
    # column, blank to the right. The Sheets API (and `gsheets get`) drops
    # trailing empty cells, so row 1 comes back RAGGED: it can end at the
    # last label while the header row runs on. Walk every header column,
    # not just the cells row 1 returned, so a blank or missing cell to the
    # right of a label inherits it. A column left of the first label still
    # has no approach.
    col_approach: dict[int, str] = {}
    last = None
    for i in range(max(len(approach_row), len(header))):
        cell = approach_row[i] if i < len(approach_row) else ''
        v = str(cell or '').strip()
        if v:
            last = v.upper()
        if last:
            col_approach[i] = last.lower()

    magnet_id_at_col: dict[int, str] = {}
    for i in range(2, len(header)):
        cell = str(_cell(header, i) or '').strip()
        if not cell:
            continue
        # Leading 'M'/'m' accepted and dropped here too (same normalisation
        # as `_normalize_magnet_id`): a header like 'M92 · TEST · ...' must
        # resolve to magnet 92, same as '92 · ...'.
        m = re.match(r'^[Mm]?(\d+)\s*(?:·|-|:)?\s*(.*)$', cell)
        if not m:
            problems.append(Problem('error', 'oc:matrix_header_bad', 'Hook x magnet', header_idx + 1,
                                     _col_letter(i), f'unreadable column header: {cell!r}'))
            continue
        mid, mname = m.group(1), m.group(2).strip()
        magnet_id_at_col[i] = mid
        magnet = magnets_by_id.get(mid)
        if magnet is None:
            problems.append(Problem('error', 'oc:matrix_unknown_magnet', 'Hook x magnet', header_idx + 1,
                                     _col_letter(i), f'no magnet with id {mid}'))
        elif mname and magnet.name and mname.lower() != magnet.name.lower():
            problems.append(Problem('warning', 'oc:matrix_name_mismatch', 'Hook x magnet', header_idx + 1,
                                     _col_letter(i), f'column says {mname!r}, magnet {mid} is named {magnet.name!r}'))

    ticks: set = set()
    section = None
    for r in range(header_idx + 1, len(rows)):
        row = rows[r]
        col_a = str(_cell(row, 0) or '').strip()
        col_b = str(_cell(row, 1) or '').strip()
        if col_a == '' and col_b.upper() in SECTION_LABELS:
            section = col_b.lower()
            continue
        if not any(str(c or '').strip() for c in row):
            continue
        if col_a == '':
            problems.append(Problem('warning', 'oc:row_no_id', 'Hook x magnet', r + 1, 'A', 'row has no hook id'))
            continue
        hook_id = col_a
        hook = hooks_by_id.get(hook_id)
        if hook is None:
            problems.append(Problem('error', 'oc:matrix_unknown_hook', 'Hook x magnet', r + 1, 'A',
                                     f'no hook with id {hook_id}'))
            continue
        for i, mid in magnet_id_at_col.items():
            cell = str(_cell(row, i)).strip()
            if cell == '':
                continue
            cell_u = cell.upper()
            if cell_u not in ('TRUE', 'FALSE'):
                problems.append(Problem('error', 'oc:tick_bad', 'Hook x magnet', r + 1, _col_letter(i),
                                         f'tick cell is not TRUE/FALSE: {cell!r}'))
                continue
            if cell_u != 'TRUE':
                continue
            magnet_approach = col_approach.get(i)
            if section != magnet_approach:
                problems.append(Problem('error', 'oc:tick_cross_approach', 'Hook x magnet', r + 1, _col_letter(i),
                                         f'{hook_id} ({section}) ticked against magnet {mid} ({magnet_approach})'))
                continue
            if section == 'sales':
                ticks.add((hook_id, mid))
    return frozenset(ticks), problems


def _resolve_asset_refs(magnets, assets_by_id: dict):
    problems = []
    for m in magnets:
        if m.approach != 'sales':
            continue
        live = m.live
        sev = 'error' if live else 'warning'
        for aid in m.assets:
            asset = assets_by_id.get(aid)
            if asset is None:
                problems.append(Problem(sev, 'oc:asset_unknown', 'Lead magnets', None, 'Reply context',
                                         f'magnet {m.id} names unknown asset {aid}'))
            elif asset.approach != 'sales':
                problems.append(Problem(sev, 'oc:asset_not_sales', 'Lead magnets', None, 'Reply context',
                                         f'magnet {m.id} names asset {aid}, which is not a SALES asset'))
            elif asset.status == 'dropped':
                problems.append(Problem(sev, 'oc:asset_dropped', 'Lead magnets', None, 'Reply context',
                                         f'magnet {m.id} names asset {aid}, which is Dropped'))
            elif not asset.link:
                problems.append(Problem(sev, 'oc:asset_no_link', 'Lead magnets', None, 'Reply context',
                                         f'magnet {m.id} names asset {aid}, which has no Link'))
    return problems


def _promise_and_window_warnings(hooks, magnets):
    problems = []
    for m in magnets:
        if m.approach != 'sales' or not m.live:
            continue
        text = f'{m.copy} {m.reply_context}'
        if _PROMISE_OVER_5_DAYS_RE.search(text):
            problems.append(Problem('warning', 'oc:promise_over_5_days', 'Lead magnets', None, 'Copy / Reply context',
                                     f'magnet {m.id} names a period over 5 days'))
    for h in hooks:
        if h.approach != 'sales' or not h.live or h.signal != 'listing':
            continue
        lo_hi = h.criteria.get('listing_days')
        if lo_hi and not (30 <= lo_hi[0] and lo_hi[1] <= 69):
            problems.append(Problem('warning', 'oc:listing_window_outside_default', 'Hooks', None, 'Criteria',
                                     f'hook {h.id} listing_days {lo_hi} outside the 30-69 default'))
    return problems


def _post_build_warnings(cfg: OutreachCopy):
    problems = []
    live_hooks_with_pair, live_magnets_with_pair = set(), set()
    for p in cfg.live_pairs():
        live_hooks_with_pair.add(p.hook_id)
        live_magnets_with_pair.add(p.magnet_id)
    for h in cfg.hooks.values():
        if h.live and h.id not in live_hooks_with_pair:
            problems.append(Problem('warning', 'oc:live_hook_unpaired', 'Hooks', None, None,
                                     f'hook {h.id} is Live with no live pair'))
    for m in cfg.magnets.values():
        if m.live and m.id not in live_magnets_with_pair:
            problems.append(Problem('warning', 'oc:live_magnet_unpaired', 'Lead magnets', None, None,
                                     f'magnet {m.id} is Live with no live pair'))
    for lvl, buckets in cfg.coverage().items():
        if not buckets['always']:
            problems.append(Problem('warning', 'oc:coverage_gap', 'Hook x magnet', None, None,
                                     f'{lvl} has no always-fit live pair'))
    for hook_id, magnet_id in cfg.ticks:
        hook, magnet = cfg.hooks.get(hook_id), cfg.magnets.get(magnet_id)
        if hook and magnet and hook.live and magnet.live and not (set(hook.levels) & set(magnet.levels)):
            problems.append(Problem('warning', 'oc:pair_no_level', 'Hook x magnet', None, None,
                                     f'{hook_id}x{magnet_id} shares no level'))
    return problems


# ----------------------------------------------------------------- build

# ---------------------------------------------------------- Email 1 by pair

def _pair_slot_problems(text: str) -> list:
    """Every `{{x}}` in `text` that is not one of PAIR_SLOTS, plus any brace
    left once the valid slots are gone (`{{listing name}}`, `{company}`)."""
    bad = [m.group(1) for m in _PLACEHOLDER_RE.finditer(text or '') if m.group(1) not in PAIR_SLOTS]
    rest = _PLACEHOLDER_RE.sub('', text or '')
    if '{' in rest or '}' in rest:
        bad.append('a malformed {...}')
    return bad


def _required_pairs(ticks, hooks_by_id: dict, magnets_by_id: dict) -> set:
    """The pairs `live_pairs()` would offer: ticked, both sales and Live,
    at least one shared level. Each one needs a pair email."""
    out = set()
    for hook_id, magnet_id in ticks:
        hook, magnet = hooks_by_id.get(hook_id), magnets_by_id.get(magnet_id)
        if (hook is None or magnet is None or hook.approach != 'sales' or magnet.approach != 'sales'
                or not hook.live or not magnet.live):
            continue
        if any(lvl in hook.levels and lvl in magnet.levels for lvl in LEVELS):
            out.add((hook_id, magnet_id))
    return out


def _find_pair_header(rows):
    for i, row in enumerate(rows):
        if _norm_header(_cell(row, 0)) == 'hook':
            return i
    return None


def _parse_pair_emails(rows, hooks_by_id: dict, magnets_by_id: dict, ticks) -> tuple[dict, list]:
    """'Email 1 by pair' -> ({(hook_id, magnet_id): {'subject', 'body'}},
    problems). Errors: a ticked Live pair with no row, or a blank Subject or
    Email 1 (`oc:pair_email_missing`); a slot outside PAIR_SLOTS on a Live
    pair's row (`oc:pair_slot_unknown`, a warning on any other row); the
    same pair twice (`oc:pair_email_duplicate`); a bad id (`oc:id_bad`). A
    row for an unknown or unticked pair is a warning (`oc:pair_email_unused`).
    Magnet ids take the optional 'M' (`_normalize_magnet_id`); hook ids are
    upper-cased. Notes and any other column are never read."""
    tab = PAIR_EMAILS_TAB
    problems: list = []
    out: dict = {}
    header_idx = _find_pair_header(rows)
    if header_idx is None:
        if any(_cell(r, i) for r in rows for i in range(len(r))):
            return {}, [Problem('error', 'oc:tab_unreadable', tab, None, None,
                                'no header row (column A "Hook"): want Hook | Magnet | Subject | Email 1 | Notes')]
        data, cols = [], {}
    else:
        cols, p = _resolve_columns(tab, rows[header_idx], PAIR_EMAILS_FIELDS)
        if p:
            return {}, p
        data = rows[header_idx + 1:]
    if len(rows) >= _RANGE_ROW_LIMIT['pair_emails']:
        problems.append(Problem('error', 'oc:range_full', tab, None, None,
                                f'{len(rows)} rows at or beyond the configured range; widen OPTIONAL_RANGES'))
    required = _required_pairs(ticks, hooks_by_id, magnets_by_id)
    seen: dict = {}
    for offset, row in enumerate(data):
        row_num = header_idx + 2 + offset
        hook_raw, magnet_raw = _cell(row, cols['hook']).strip(), _cell(row, cols['magnet']).strip()
        subject = _rewrite_alias_placeholders(_cell(row, cols['subject']))
        body = _rewrite_alias_placeholders(_cell(row, cols['body']))
        if not (hook_raw or magnet_raw or subject or body):
            continue
        hook_id, magnet_id = hook_raw.upper(), _normalize_magnet_id(magnet_raw)
        if not _ID_RE['hooks'].match(hook_id) or not _ID_RE['magnets'].match(magnet_id):
            problems.append(Problem('error', 'oc:id_bad', tab, row_num, 'Hook/Magnet',
                                    f'want a hook id like H90 and a magnet id like M92 or 92, got '
                                    f'{hook_raw!r} / {magnet_raw!r}'))
            continue
        key = (hook_id, magnet_id)
        if key in seen:
            problems.append(Problem('error', 'oc:pair_email_duplicate', tab, row_num, 'Hook/Magnet',
                                    f'{hook_id}x{magnet_id} is already on row {seen[key]}: keep one row per pair'))
            continue
        seen[key] = row_num
        sev = 'error' if key in required else 'warning'
        for column, text in (('Subject', subject), ('Email 1', body)):
            bad = _pair_slot_problems(text)
            if bad:
                problems.append(Problem(sev, 'oc:pair_slot_unknown', tab, row_num, column,
                                        f'{bad} is not a slot; slots are '
                                        + ', '.join('{{' + s + '}}' for s in PAIR_SLOTS)))
        hook, magnet = hooks_by_id.get(hook_id), magnets_by_id.get(magnet_id)
        if hook is None or magnet is None or hook.approach != 'sales' or magnet.approach != 'sales':
            problems.append(Problem('warning', 'oc:pair_email_unused', tab, row_num, None,
                                    f'{hook_id}x{magnet_id}: no such sales hook and magnet; row not exported'))
            continue
        if key not in ticks:
            problems.append(Problem('warning', 'oc:pair_email_unused', tab, row_num, None,
                                    f'{hook_id}x{magnet_id} is not ticked in Hook x magnet'))
        if subject.strip() and body.strip():
            out[key] = {'subject': subject, 'body': body}
    for hook_id, magnet_id in sorted(required, key=lambda t: (_id_num(t[0]), _id_num(t[1]))):
        if (hook_id, magnet_id) not in out:
            problems.append(Problem('error', 'oc:pair_email_missing', tab, seen.get((hook_id, magnet_id)), None,
                                    f'{hook_id}x{magnet_id} is ticked and Live: write its Subject and Email 1 '
                                    f'on {tab!r} (one row per pair)'))
    return out, problems


def read_sheet(client, optional: bool = True) -> dict:
    """`{'hooks','magnets','matrix','assets'}`, each the raw rows `client.get`
    returns, plus `'pair_emails'` (OPTIONAL_RANGES) when `optional` and the
    client has that range. `client` only needs a `.get(a1) -> list[list]`;
    propagates whatever the client raises (the caller — `require_fresh` —
    wraps that as `config:sheet_unreadable`), except a KeyError on an
    optional range, which means the client has no such range (see
    OPTIONAL_RANGES)."""
    raw = {name: client.get(a1) for name, a1 in RANGES.items()}
    for name, a1 in (OPTIONAL_RANGES.items() if optional else ()):
        try:
            raw[name] = client.get(a1)
        except KeyError:
            pass
    return raw


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def fingerprint(raw: dict) -> str:
    """sha256 of exactly the cells the code reads: for Hooks/Lead
    magnets/Follow-up assets, only the columns named in the `*_FIELDS`
    maps (so Evidence/Luka call/Source/etc. never move it); for Hook x
    magnet, every cell (it is all structural). Every cell is right-
    stripped and trailing blank cells/rows are dropped."""
    parts = []
    for tab_key, fields_map in (('hooks', HOOKS_FIELDS), ('magnets', MAGNETS_FIELDS), ('assets', ASSETS_FIELDS)):
        rows = raw.get(tab_key) or []
        tab_repr = []
        if rows:
            try:
                header_idx = _find_header_row(rows)
            except ValueError:
                header_idx = 0   # no header row at all; build() reports oc:tab_unreadable separately
            positions = _header_positions(rows[header_idx])
            idxs = sorted({positions[norm][0] for norm in fields_map.values() if positions.get(norm)})
            for row in rows[header_idx + 1:]:
                cells = [str(_cell(row, i)).rstrip() for i in idxs]
                while cells and cells[-1] == '':
                    cells.pop()
                tab_repr.append(cells)
            while tab_repr and not tab_repr[-1]:
                tab_repr.pop()
        parts.append(tab_repr)
    matrix_rows = raw.get('matrix') or []
    mrepr = []
    for row in matrix_rows:
        cells = [str(c if c is not None else '').rstrip() for c in row]
        while cells and cells[-1] == '':
            cells.pop()
        mrepr.append(cells)
    while mrepr and not mrepr[-1]:
        mrepr.pop()
    parts.append(mrepr)
    # 'Email 1 by pair': its four read columns (never Notes), added only when
    # it holds something, so a sheet or fixture without it fingerprints
    # exactly as before the tab existed.
    prows = raw.get('pair_emails') or []
    header_idx = _find_pair_header(prows)
    prepr = []
    if header_idx is not None:
        positions = _header_positions(prows[header_idx])
        idxs = sorted({positions[norm][0] for norm in PAIR_EMAILS_FIELDS.values() if positions.get(norm)})
        for row in prows[header_idx + 1:]:
            cells = [str(_cell(row, i)).rstrip() for i in idxs]
            while cells and cells[-1] == '':
                cells.pop()
            prepr.append(cells)
    else:
        prepr = [[str(_cell(row, i)).rstrip() for i in range(len(row))] for row in prows]
        prepr = [[c for c in r] for r in prepr if any(r)]
    while prepr and not prepr[-1]:
        prepr.pop()
    if prepr:
        parts.append(['pair_emails', prepr])
    return 'sha256:' + hashlib.sha256(_canon(parts).encode()).hexdigest()


def _pair_email_list(pair_emails: dict) -> list:
    return [{'hook': h, 'magnet': m, 'subject': v['subject'], 'body': v['body']}
            for (h, m), v in sorted((pair_emails or {}).items(), key=lambda kv: (_id_num(kv[0][0]), _id_num(kv[0][1])))]


def _version_canon(hooks: dict, magnets: dict, follow_up_assets: dict, ticks, email_1_frame: str = EMAIL_1_FRAME,
                   pair_emails: dict | None = None) -> str:
    def hd(h): return {'id': h.id, 'name': h.name, 'approach': h.approach, 'status': h.status, 'subject': h.subject,
                        'signal': h.signal, 'signal_text': h.signal_text, 'levels': list(h.levels),
                        'criteria': h.criteria, 'criteria_text': h.criteria_text, 'how_to_write': h.how_to_write,
                        'example': h.example, 'reply_notes': h.reply_notes}

    def md(m): return {'id': m.id, 'name': m.name, 'approach': m.approach, 'status': m.status,
                        'what_they_get': m.what_they_get, 'copy': m.copy, 'email_2': m.email_2,
                        'email_3': m.email_3, 'reply_context': m.reply_context, 'levels': list(m.levels),
                        'criteria': m.criteria, 'criteria_text': m.criteria_text,
                        'placeholders': list(m.placeholders), 'assets': list(m.assets)}

    def ad(a): return {'id': a.id, 'name': a.name, 'approach': a.approach, 'status': a.status, 'what': a.what,
                        'when': a.when, 'who': a.who, 'link': a.link}

    payload = {
        'schema': SCHEMA, 'email_1_frame': email_1_frame,
        'hooks': [hd(h) for h in sorted(hooks.values(), key=lambda h: _id_num(h.id))],
        'magnets': [md(m) for m in sorted(magnets.values(), key=lambda m: _id_num(m.id))],
        'follow_up_assets': [ad(a) for a in sorted(follow_up_assets.values(), key=lambda a: _id_num(a.id))],
        'ticks': sorted([list(t) for t in ticks], key=lambda t: (_id_num(t[0]), _id_num(t[1]))),
    }
    # Only when there are any: an export made before 'Email 1 by pair' keeps
    # its version (so it still loads), and any change to a pair email's
    # subject or body changes the version.
    if pair_emails:
        payload['pair_emails'] = _pair_email_list(pair_emails)
    return _canon(payload)


def build(raw: dict, exported_at: str):
    """`(OutreachCopy|None, list[Problem])`. `None` exactly when at least
    one `Problem` is an error."""
    problems: list = []
    hook_rows, p = _parse_hooks(raw.get('hooks') or [])
    problems += p
    magnet_rows, p = _parse_magnets(raw.get('magnets') or [])
    problems += p
    asset_rows, p = _parse_assets(raw.get('assets') or [])
    problems += p

    hooks_all = {h.id: h for h in hook_rows}
    magnets_all = {m.id: m for m in magnet_rows}
    assets_all = {a.id: a for a in asset_rows}

    ticks, p = _parse_matrix(raw.get('matrix') or [], hooks_all, magnets_all)
    problems += p
    problems += _resolve_asset_refs(magnet_rows, assets_all)
    problems += _promise_and_window_warnings(hook_rows, magnet_rows)
    pair_emails: dict = {}
    if 'pair_emails' in raw:   # the tab was read (a raw dict without the key predates it)
        pair_emails, p = _parse_pair_emails(raw.get('pair_emails') or [], hooks_all, magnets_all, ticks)
        problems += p

    if any(pr.severity == 'error' for pr in problems):
        return None, problems

    hooks = {h.id: h for h in hook_rows if h.approach == 'sales'}
    magnets = {m.id: m for m in magnet_rows if m.approach == 'sales'}
    assets = {a.id: a for a in asset_rows if a.approach == 'sales'}
    sales_ticks = frozenset((h, m) for h, m in ticks if h in hooks and m in magnets)

    version = 'oc-' + hashlib.sha256(_version_canon(hooks, magnets, assets, sales_ticks,
                                                    pair_emails=pair_emails).encode()).hexdigest()[:10]
    fp = fingerprint(raw)

    cfg = OutreachCopy(version=version, exported_at=exported_at, fingerprint=fp, email_1_frame=EMAIL_1_FRAME,
                        hooks=hooks, magnets=magnets, assets=assets, ticks=sales_ticks, warnings=(),
                        pair_emails=pair_emails)
    problems += _post_build_warnings(cfg)
    warn_text = tuple(f'{pr.code}: {pr.message}' for pr in problems if pr.severity == 'warning')
    cfg = replace(cfg, warnings=warn_text)
    return cfg, problems


# ------------------------------------------------------------------- YAML

def _block_eligible(text: str) -> bool:
    if not isinstance(text, str) or '\n' not in text:
        return False
    if text.startswith('\n') or text.endswith('\n'):
        return False       # ambiguous to reconstruct losslessly; JSON string instead
    if '\t' in text:
        return False
    return not any(line.startswith((' ', '\t')) for line in text.split('\n'))


def _write_scalar(key: str, value, indent: int) -> list:
    pad = ' ' * indent
    if _block_eligible(value):
        out = [f'{pad}{key}: |-']
        bpad = ' ' * (indent + 2)
        for line in value.split('\n'):
            out.append(f'{bpad}{line}' if line else '')
        return out
    return [f'{pad}{key}: {json.dumps(value, ensure_ascii=False)}']


def _write_record_list(key: str, records: list, field_order: list, indent: int) -> list:
    """`key:` at `indent`; each `- field: value` item's dash at `indent+2`
    (where `_read_record_list(lines, i, indent+2)` expects it); sibling
    fields of that item at `indent+4` ("+2" past the dash, CONTEXT.md
    §3.3's "list-of-map items, with siblings at +2")."""
    out = [f'{" " * indent}{key}:']
    if not records:
        out[-1] = f'{" " * indent}{key}: []'
        return out
    dash_indent = indent + 2
    field_indent = dash_indent + 2
    for rec in records:
        first = True
        for fname in field_order:
            val = rec[fname]
            lines = _write_scalar(fname, val, field_indent)
            if first:
                lines[0] = f'{" " * dash_indent}- {lines[0][field_indent:]}'
                first = False
            out.extend(lines)
    return out


def dumps(cfg: OutreachCopy) -> str:
    hooks_sorted = sorted(cfg.hooks.values(), key=lambda h: _id_num(h.id))
    magnets_sorted = sorted(cfg.magnets.values(), key=lambda m: _id_num(m.id))
    assets_sorted = sorted(cfg.assets.values(), key=lambda a: _id_num(a.id))
    pairs = cfg.live_pairs()

    lines = [
        '# GENERATED FILE. Never edit by hand; edit the Outreach Copy sheet and re-export.',
        f'# Contract: {CONTRACT_DOC}',
        '',
        f'schema: {json.dumps(SCHEMA)}',
        f'version: {json.dumps(cfg.version, ensure_ascii=False)}',
        f'exported_at: {json.dumps(cfg.exported_at, ensure_ascii=False)}',
        f'source: {json.dumps({"sheet_id": SHEET_ID, "fingerprint": cfg.fingerprint}, ensure_ascii=False)}',
    ]
    lines += _write_scalar('email_1_frame', cfg.email_1_frame, 0)
    lines.append('')

    hook_fields = ['id', 'name', 'approach', 'status', 'subject', 'signal', 'signal_text', 'levels', 'criteria',
                   'criteria_text', 'how_to_write', 'example', 'reply_notes']
    lines += _write_record_list('hooks', [
        {'id': h.id, 'name': h.name, 'approach': h.approach, 'status': h.status, 'subject': h.subject,
         'signal': h.signal, 'signal_text': h.signal_text, 'levels': list(h.levels), 'criteria': h.criteria,
         'criteria_text': h.criteria_text, 'how_to_write': h.how_to_write, 'example': h.example,
         'reply_notes': h.reply_notes} for h in hooks_sorted], hook_fields, 0)
    lines.append('')

    magnet_fields = ['id', 'name', 'approach', 'status', 'what_they_get', 'copy', 'email_2', 'email_3',
                      'reply_context', 'levels', 'criteria', 'criteria_text', 'placeholders', 'assets']
    lines += _write_record_list('magnets', [
        {'id': m.id, 'name': m.name, 'approach': m.approach, 'status': m.status, 'what_they_get': m.what_they_get,
         'copy': m.copy, 'email_2': m.email_2, 'email_3': m.email_3, 'reply_context': m.reply_context,
         'levels': list(m.levels), 'criteria': m.criteria, 'criteria_text': m.criteria_text,
         'placeholders': list(m.placeholders), 'assets': list(m.assets)} for m in magnets_sorted], magnet_fields, 0)
    lines.append('')

    asset_fields = ['id', 'name', 'approach', 'status', 'what', 'when', 'who', 'link']
    lines += _write_record_list('follow_up_assets', [
        {'id': a.id, 'name': a.name, 'approach': a.approach, 'status': a.status, 'what': a.what, 'when': a.when,
         'who': a.who, 'link': a.link} for a in assets_sorted], asset_fields, 0)
    lines.append('')

    tick_list = sorted(cfg.ticks, key=lambda t: (_id_num(t[0]), _id_num(t[1])))
    lines.append('ticks:' if tick_list else 'ticks: []')
    for h, m in tick_list:
        lines.append(f'  - {json.dumps([h, m], ensure_ascii=False)}')
    lines.append('')

    if cfg.pair_emails:   # written only when there are any: old exports stay byte-identical
        lines += _write_record_list('pair_emails', _pair_email_list(cfg.pair_emails),
                                    ['hook', 'magnet', 'subject', 'body'], 0)
        lines.append('')

    pair_fields = ['key', 'hook', 'magnet', 'levels', 'always']
    lines += _write_record_list('live_pairs', [
        {'key': p.key, 'hook': p.hook_id, 'magnet': p.magnet_id, 'levels': list(p.levels), 'always': p.always}
        for p in pairs], pair_fields, 0)
    lines.append('')

    lines.append(f'coverage: {json.dumps(cfg.coverage(), ensure_ascii=False)}')
    lines.append('')

    lines.append('warnings:' if cfg.warnings else 'warnings: []')
    for w in cfg.warnings:
        lines.append(f'  - {json.dumps(w, ensure_ascii=False)}')
    lines.append('')
    return '\n'.join(lines)


def _read_block_literal(lines: list, i: int, indent: int) -> tuple:
    content: list = []
    pending_blanks = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if line == '':
            pending_blanks += 1
            i += 1
            continue
        this_indent = len(line) - len(line.lstrip(' '))
        if this_indent >= indent:
            content.extend([''] * pending_blanks)
            pending_blanks = 0
            content.append(line[indent:])
            i += 1
        else:
            break
    return '\n'.join(content), i


def _read_record_list(lines: list, i: int, indent: int) -> tuple:
    items: list = []
    n = len(lines)
    item_field_indent = indent + 2
    while i < n:
        line = lines[i]
        if line == '':
            i += 1
            continue
        this_indent = len(line) - len(line.lstrip(' '))
        if this_indent != indent or line[this_indent:this_indent + 2] != '- ':
            break
        rest = line[indent + 2:]
        km = re.match(r'^([A-Za-z_][A-Za-z0-9_]*):\s?(.*)$', rest)
        if not km:
            # a bare scalar list item (ticks/warnings use this path)
            try:
                items.append(json.loads(rest))
            except Exception as e:
                raise ConfigError('config:unparseable', f'line {i + 1}: bad list scalar: {e}')
            i += 1
            continue
        item: dict = {}
        fkey, frest = km.group(1), km.group(2)
        if frest == '|-':
            fval, i = _read_block_literal(lines, i + 1, item_field_indent + 2)
        else:
            try:
                fval = json.loads(frest)
            except Exception as e:
                raise ConfigError('config:unparseable', f'line {i + 1}: bad JSON for {fkey}: {e}')
            i += 1
        item[fkey] = fval
        while i < n:
            l2 = lines[i]
            if l2 == '':
                i += 1
                continue
            ind2 = len(l2) - len(l2.lstrip(' '))
            if ind2 != item_field_indent:
                break
            km2 = re.match(r'^([A-Za-z_][A-Za-z0-9_]*):\s?(.*)$', l2[item_field_indent:])
            if not km2:
                break
            k2, r2 = km2.group(1), km2.group(2)
            if r2 == '|-':
                v2, i = _read_block_literal(lines, i + 1, item_field_indent + 2)
            else:
                try:
                    v2 = json.loads(r2)
                except Exception as e:
                    raise ConfigError('config:unparseable', f'line {i + 1}: bad JSON for {k2}: {e}')
                i += 1
            item[k2] = v2
        items.append(item)
    return items, i


def _parse_yaml_document(text: str) -> dict:
    lines = text.split('\n')
    i, n = 0, len(lines)
    data: dict = {}
    while i < n:
        line = lines[i]
        if line == '' or line.startswith('#'):
            i += 1
            continue
        m = re.match(r'^([A-Za-z_][A-Za-z0-9_]*):\s?(.*)$', line)
        if not m:
            raise ConfigError('config:unparseable', f'line {i + 1}: not a key line: {line!r}')
        key, rest = m.group(1), m.group(2)
        if rest == '|-':
            value, i = _read_block_literal(lines, i + 1, 2)
        elif rest == '':
            value, i = _read_record_list(lines, i + 1, 2)
        else:
            try:
                value = json.loads(rest)
            except Exception as e:
                raise ConfigError('config:unparseable', f'line {i + 1}: bad JSON scalar for {key!r}: {e}')
            i += 1
        data[key] = value
    return data


def loads(text: str) -> OutreachCopy:
    try:
        data = _parse_yaml_document(text)
    except ConfigError:
        raise
    except Exception as e:
        raise ConfigError('config:unparseable', str(e))

    for required in ('schema', 'version', 'exported_at', 'source', 'email_1_frame', 'hooks', 'magnets',
                      'follow_up_assets', 'ticks'):
        if required not in data:
            raise ConfigError('config:invalid', f'missing top-level key: {required}')
    if data['schema'] != SCHEMA:
        raise ConfigError('config:schema', f'schema {data["schema"]!r} != {SCHEMA}')

    source = data.get('source')
    if not isinstance(source, dict) or 'fingerprint' not in source:
        raise ConfigError('config:invalid', "malformed 'source': missing key 'fingerprint'")

    def _hook(d):
        return Hook(id=d['id'], name=d['name'], approach=d['approach'], status=d['status'], subject=d['subject'],
                    signal=d['signal'], signal_text=d['signal_text'], levels=tuple(d['levels']),
                    criteria=d['criteria'], criteria_text=d['criteria_text'], how_to_write=d['how_to_write'],
                    example=d['example'], reply_notes=d['reply_notes'])

    def _magnet(d):
        return Magnet(id=d['id'], name=d['name'], approach=d['approach'], status=d['status'],
                      what_they_get=d['what_they_get'], copy=d['copy'], email_2=d['email_2'], email_3=d['email_3'],
                      reply_context=d['reply_context'], levels=tuple(d['levels']), criteria=d['criteria'],
                      criteria_text=d['criteria_text'], placeholders=tuple(d['placeholders']),
                      assets=tuple(d.get('assets', ())))

    def _asset(d):
        return Asset(id=d['id'], name=d['name'], approach=d['approach'], status=d['status'], what=d['what'],
                     when=d['when'], who=d['who'], link=d['link'])

    try:
        hooks = {d['id']: _hook(d) for d in data['hooks']}
        magnets = {d['id']: _magnet(d) for d in data['magnets']}
        assets = {d['id']: _asset(d) for d in data['follow_up_assets']}
        ticks = frozenset(tuple(t) for t in data['ticks'])
        # Optional: an export made before 'Email 1 by pair' has no such key.
        pair_emails = {(d['hook'], d['magnet']): {'subject': d['subject'], 'body': d['body']}
                       for d in (data.get('pair_emails') or [])}
    except (KeyError, TypeError) as e:
        raise ConfigError('config:invalid', f'malformed record: {e}')

    # Recompute from exactly what THIS FILE holds (its own email_1_frame
    # included), never the module's current `EMAIL_1_FRAME` constant — a
    # hand edit of any of these fields must be caught, and a future code
    # change to the constant must never retroactively "tamper" old files.
    recomputed = 'oc-' + hashlib.sha256(
        _version_canon(hooks, magnets, assets, ticks, data['email_1_frame'],
                       pair_emails=pair_emails).encode()).hexdigest()[:10]
    if recomputed != data['version']:
        raise ConfigError('config:tampered', f'stored version {data["version"]!r} != recomputed {recomputed!r}')

    warnings = tuple(data.get('warnings') or ())
    return OutreachCopy(version=data['version'], exported_at=data['exported_at'],
                         fingerprint=source['fingerprint'], email_1_frame=data['email_1_frame'],
                         hooks=hooks, magnets=magnets, assets=assets, ticks=ticks, warnings=warnings,
                         pair_emails=pair_emails)


def load(path: str | None = None) -> OutreachCopy:
    p = path or os.environ.get('OUTREACH_COPY_PATH') or YAML_PATH
    if not os.path.isfile(p):
        raise ConfigError('config:missing', p)
    with open(p, encoding='utf-8') as f:
        text = f.read()
    return loads(text)


def stale_reason(cfg: OutreachCopy, live_fingerprint: str) -> str | None:
    """`None` when the committed export `cfg` is what an export would write
    today, else why not. Two inputs feed an export: the sheet cells the
    code reads (the fingerprint) and the code's `EMAIL_1_FRAME` (in the
    version, never in the fingerprint, so the fingerprint stays "sheet
    cells only"). A frame changed in code leaves the sheet fingerprint
    equal, but the committed file still carries the old frame, and every
    email 1 is built from the file's frame: that export is stale too."""
    if live_fingerprint != cfg.fingerprint:
        return f'sheet fingerprint {live_fingerprint} != committed {cfg.fingerprint}'
    if cfg.email_1_frame != EMAIL_1_FRAME:
        return (f'committed email_1_frame {cfg.email_1_frame!r} != code EMAIL_1_FRAME {EMAIL_1_FRAME!r} '
                f'(re-export to apply the new frame)')
    return None


def require_fresh(client, path: str | None = None) -> OutreachCopy:
    """The committed export, refused when the sheet moved since. 'Email 1 by
    pair' is compared only when the export holds pair emails: an export made
    before the tab keeps working unchanged (frame path) until the next
    export picks the tab up (`outreach_copy check` reads every tab, so it
    already reports that export STALE). After that, any pair email edit
    makes it stale here too."""
    cfg = load(path)
    try:
        raw = read_sheet(client, optional=bool(cfg.pair_emails))
    except ConfigError:
        raise
    except Exception as e:
        raise ConfigError('config:sheet_unreadable', str(e))
    reason = stale_reason(cfg, fingerprint(raw))
    if reason:
        raise ConfigError('config:stale', reason)
    return cfg


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


if __name__ == '__main__':
    # `python3 -m tools.ingest.outreach_copy export|check|show ...` hands off
    # to the CLI (CFG-3, `outreach_copy_cli.py`). This module stays
    # import-only otherwise, so the Lambda (`loads()` via `magnet_context`)
    # never pulls in argparse/subprocess/git at module load.
    import sys as _sys

    from . import outreach_copy_cli as _cli
    _sys.exit(_cli.main())
