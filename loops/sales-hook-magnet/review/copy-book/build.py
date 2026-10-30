"""Copy Book, step 2: one static review page for Luka's phase-2 sales launch.

    PYTHONPATH=. python3 loops/sales-hook-magnet/review/copy-book/build.py <snapshot dir>
        [--out FILE] [--today YYYY-MM-DD]

Reads a snapshot written by fetch.py (or the committed test fixture) and
builds ONE HTML page showing, for the launch set Luka chose on 2026-10-30
(decisions.md, last entry):
  A) per hook: every sheet field verbatim, the text the email 1 WRITER gets
     for it and the text the REPLY agent gets for it;
  B) per magnet: every sheet field verbatim, the writer and reply-agent
     text, and what happens on a yes (link magnet or Magnet needed path);
  C) per launch pair x level: the email 1 frame before the writer edits it,
     emails 2 and 3 as code fills them, the full writer prompt and the
     reply agent's magnet section;
  D) a summary: the launch matrix and what is missing before go-live.

Everything is produced by the REAL code, never re-written here:
  - config + validator: tools.ingest.outreach_copy (`build`, `dumps`, `loads`);
  - writer prompt: tools.research.email1.prepare (offline: a synthetic plan,
    facts and a stub Attio, all inside a temp dir; NO model call);
  - emails 2-3: tools.ingest.sales_send.build_send_vars + review.fill_values;
  - reply agent: tools.ingest.magnet_context.block / MAGNET_EXTRA and
    tools.ingest.reply_agent (magnet_link_rule, magnet_delivery_brief,
    build_messages, load_pack).

Offline and read-only: never exports, never touches S3, Attio, Smartlead,
Slack or the sheet, never writes outside a temp dir and --out.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from tools.ingest import chase  # noqa: E402
from tools.ingest import magnet_context as mc  # noqa: E402
from tools.ingest import outreach_copy as oc  # noqa: E402
from tools.ingest import reply_agent as ra  # noqa: E402
from tools.ingest import review, sales_send  # noqa: E402
from tools.research import email1  # noqa: E402

# ---------------------------------------------------------------- the launch set
# Luka 2026-10-30 (context/process/decisions.md, last entry).
LAUNCH_HOOKS = ('H90', 'H92', 'H1')
LAUNCH_MAGNETS = ('92', '93', '10', '11', '19')
LAUNCH_PAIRS = (('H90', '92'), ('H90', '93'), ('H90', '10'),
                ('H92', '92'), ('H92', '93'),
                ('H1', '92'), ('H1', '93'), ('H1', '10'), ('H1', '11'), ('H1', '19'))
LAUNCH_LEVELS = ('L4', 'L3')
LAUNCH_SIGNAL = {'H90': 'none', 'H92': 'hiring', 'H1': 'listing'}
RULINGS = {
    'H90': 'Direct: the fallback when there is no usable personalization, no podcast/advice story and no hiring or slow-listing signal.',
    'H92': 'Hiring leasing agents: the hiring signal. Both signals at one firm: split between hooks (one colleague H92, another H1).',
    'H1': 'Slow listing: the listing signal.',
    '92': 'Direct pitch + video.',
    '93': 'Direct question + video ("1. yes").',
    '10': 'Their listing, live demo: "i\'ll create it and provide it via link on reply. i produce asap".',
    '11': 'Mystery-shop their leasing team.',
    '19': 'You vs nearby competitors: "2. yes": 20, not 3.',
}
NO_SUBJECT = '[no subject in the sheet yet]'

# Clearly fake sample people (never a real firm or person).
ACCOUNT_ID = 'sample-oakridge'
DOMAIN = 'oakridge-pm.example'
COMPANY_FULL = 'Oakridge Property Management'
CAMPAIGNS = {'L4': (1, 'sales/Leasing/L4/C-suite/11-250/magnet'),
             'L3': (2, 'sales/Leasing/L3/Head/11-250/magnet')}
SAMPLE = {
    'L4': {'record_id': 'sample-jordan-reyes', 'name': 'Jordan Reyes', 'first': 'Jordan', 'last': 'Reyes',
           'job_title': 'CEO', 'persona': 'C-suite', 'email': 'jordan@oakridge-pm.example'},
    'L3': {'record_id': 'sample-sam-patel', 'name': 'Sam Patel', 'first': 'Sam', 'last': 'Patel',
           'job_title': 'Head of Leasing', 'persona': 'Head of leasing', 'email': 'sam@oakridge-pm.example'},
}
LISTING = {'name': '2-bed at 412 Oak St', 'days': 41}
HIRING = {'title': 'Leasing Agent', 'board': 'LinkedIn', 'posted_days_ago': 3}
SAMPLE_REPLY = 'Sure, send it over.'
SAMPLE_REPLY_PAIR = ('H1', '93', 'L4')

HOOK_FIELDS = (('Hook', 'hook'), ('Subject', 'subject'), ('Approach', 'approach'), ('Status', 'status'),
               ('Signal', 'signal'), ('Signal research must find', 'signal research must find'),
               ('Levels', 'levels'), ('Criteria', 'criteria'), ('How to write it', 'how to write it'),
               ('Example', 'example'), ('Reply notes', 'reply notes'))
MAGNET_FIELDS = (('Lead magnet', 'lead magnet'), ('Status', 'status'), ('What they get', 'what they get'),
                 ('Copy', 'copy'), ('Email 2', 'email 2'), ('Email 3', 'email 3'),
                 ('Reply context', 'reply context'), ("Who it's for", "who it's for"),
                 ('Levels', 'levels'), ('Criteria', 'criteria'), ('Their effort', 'their effort'))
SNAPSHOT_KEYS = ('hooks', 'magnets', 'matrix', 'assets')


# ------------------------------------------------------------------- snapshot

def load_snapshot(path: str) -> tuple[dict, dict]:
    raw = {}
    for key in SNAPSHOT_KEYS:
        with open(os.path.join(path, f'{key}.json'), encoding='utf-8') as f:
            raw[key] = json.load(f)
    meta = {}
    if os.path.isfile(os.path.join(path, 'meta.json')):
        with open(os.path.join(path, 'meta.json'), encoding='utf-8') as f:
            meta = json.load(f)
    return raw, meta


def _rid(tab: str, cell) -> str:
    text = str(cell or '').strip()
    return oc._normalize_magnet_id(text) if tab == 'magnets' else text


def sheet_rows(raw: dict, tab: str) -> dict:
    """{id: {'row': sheet row number, 'cells': {normalised header: verbatim cell}}}
    for every row with an id (the export's own header rule, oc._norm_header)."""
    rows = raw.get(tab) or []
    h = oc._find_header_row(rows)
    headers = [oc._norm_header(c) for c in rows[h]]
    out = {}
    for i, row in enumerate(rows[h + 1:], start=h + 2):
        rid = _rid(tab, row[0] if row else '')
        if not rid or rid in out:
            continue
        cells = {}
        for j, name in enumerate(headers):
            if name and name not in cells:
                cells[name] = str(row[j]) if j < len(row) and row[j] is not None else ''
        out[rid] = {'row': i, 'cells': cells}
    return out


def _set_cell(row: list, j: int, value: str) -> None:
    while len(row) <= j:
        row.append('')
    row[j] = value


def overlay(raw: dict, *, statuses: dict, ticks=(), untick_others: bool = False) -> dict:
    """A deep copy of the raw rows with some Status cells and Hook x magnet
    ticks changed (the sheet itself is never touched). `statuses` maps
    ('hooks'|'magnets', id) -> status text, or a callable(tab, id, old) ->
    new status text."""
    out = json.loads(json.dumps(raw))
    for tab in ('hooks', 'magnets'):
        rows = out[tab]
        h = oc._find_header_row(rows)
        col = [oc._norm_header(c) for c in rows[h]].index('status')
        for row in rows[h + 1:]:
            rid = _rid(tab, row[0] if row else '')
            if not rid:
                continue
            old = str(row[col]) if col < len(row) else ''
            new = statuses(tab, rid, old) if callable(statuses) else statuses.get((tab, rid))
            if new is not None:
                _set_cell(row, col, new)
    rows = out['matrix']
    h = oc._find_header_row(rows)
    cols = {}
    for j, cell in enumerate(rows[h][2:], start=2):
        lead = str(cell or '').split('·')[0].strip()
        mid = oc._normalize_magnet_id(lead)
        if mid.isdigit() and mid not in cols:
            cols[mid] = j
    want = {tuple(t) for t in ticks}
    for row in rows[h + 1:]:
        hid = str(row[0] if row else '').strip()
        if not hid.startswith('H'):
            continue
        for mid, j in cols.items():
            if (hid, mid) in want:
                _set_cell(row, j, 'TRUE')
            elif untick_others and j < len(row) and str(row[j]).strip().upper() == 'TRUE':
                row[j] = 'FALSE'
    return out


def sheet_ticks(raw: dict) -> set:
    """Every (hook, magnet) ticked TRUE in the sheet as it is."""
    rows = raw['matrix']
    h = oc._find_header_row(rows)
    cols = {}
    for j, cell in enumerate(rows[h][2:], start=2):
        mid = oc._normalize_magnet_id(str(cell or '').split('·')[0].strip())
        if mid.isdigit():
            cols.setdefault(mid, j)
    out = set()
    for row in rows[h + 1:]:
        hid = str(row[0] if row else '').strip()
        for mid, j in cols.items():
            if hid.startswith('H') and j < len(row) and str(row[j]).strip().upper() == 'TRUE':
                out.add((hid, mid))
    return out


# ----------------------------------------------------------------- validation

def launch_problems(raw: dict, rows: dict) -> dict:
    """The validator's verdict IF the launch set went Live with its pairs
    ticked: oc.build on an overlay (launch rows Live, launch pairs TRUE),
    problems grouped per launch row ('H1', '92', ...), the matrix and the rest."""
    statuses = {('hooks', h): 'Live' for h in LAUNCH_HOOKS}
    statuses.update({('magnets', m): 'Live' for m in LAUNCH_MAGNETS})
    cfg, problems = oc.build(overlay(raw, statuses=statuses, ticks=LAUNCH_PAIRS), '1970-01-01T00:00:00Z')
    by_row = {('Hooks', rows['hooks'][h]['row']): h for h in LAUNCH_HOOKS if h in rows['hooks']}
    by_row.update({('Lead magnets', rows['magnets'][m]['row']): m
                   for m in LAUNCH_MAGNETS if m in rows['magnets']})
    out: dict = {k: [] for k in LAUNCH_HOOKS + LAUNCH_MAGNETS}
    out['matrix'], out['other'] = [], []
    for p in problems:
        key = by_row.get((p.tab, p.row))
        if key:
            out[key].append(p)
        elif p.tab == 'Hook x magnet':
            out['matrix'].append(p)
    return {'ok': cfg is not None, 'groups': out,
            'errors': sum(1 for p in problems if p.severity == 'error')}


# ------------------------------------------------------------- preview config

def _version(cfg) -> str:
    """The version `oc.loads` recomputes (so `email1.prepare`'s own `oc.load`
    accepts the preview file)."""
    canon = oc._version_canon(cfg.hooks, cfg.magnets, cfg.assets, cfg.ticks, cfg.email_1_frame)
    return 'oc-' + hashlib.sha256(canon.encode()).hexdigest()[:10]


def with_ticks(cfg, ticks) -> object:
    cfg = replace(cfg, ticks=frozenset(tuple(t) for t in ticks))
    return replace(cfg, version=_version(cfg))


def _levels(have: tuple) -> tuple:
    return tuple(lv for lv in oc.LEVELS if lv in set(have) | set(LAUNCH_LEVELS))


def preview_config(raw: dict, rows: dict) -> tuple[object, dict]:
    """(cfg, fills): what WOULD go out. Parsed by oc.build from the sheet with
    every hook/magnet row set to Idea (so no row's gaps block the parse),
    then the launch rows flipped Live and only the launch pairs ticked. Where
    the sheet is still blank for a launch row, the preview fills only what
    Luka already ruled (signal, L4/L3) or marks the gap (no subject); each
    fill is listed per row in `fills` and shown on the page."""
    def idea(tab, rid, old):
        return old if old.strip().lower() == 'dropped' else 'Idea'
    base, problems = oc.build(overlay(raw, statuses=idea), '1970-01-01T00:00:00Z')
    if base is None:
        errs = '; '.join(str(p) for p in problems if p.severity == 'error')
        raise SystemExit(f'the sheet does not parse even with every row set to Idea: {errs}')
    fills: dict = {k: [] for k in LAUNCH_HOOKS + LAUNCH_MAGNETS}
    hooks, magnets = dict(base.hooks), dict(base.magnets)
    for hid in LAUNCH_HOOKS:
        h = hooks.get(hid)
        if h is None:
            raise SystemExit(f'launch hook {hid} is not a SALES row in the sheet')
        cells = rows['hooks'][hid]['cells']
        changes = {'status': 'live'}
        want = LAUNCH_SIGNAL[hid]
        if not cells.get('signal', '').strip():
            changes['signal'] = want
            fills[hid].append(f'Signal is blank in the sheet: preview uses "{want}" (your ruling)')
        elif h.signal != want:
            fills[hid].append(f'Signal in the sheet is "{h.signal}", your ruling says "{want}": preview keeps the sheet')
        if not h.subject.strip():
            changes['subject'] = NO_SUBJECT
            fills[hid].append(f'Subject is blank in the sheet: preview shows "{NO_SUBJECT}"')
        if _levels(h.levels) != h.levels:
            changes['levels'] = _levels(h.levels)
            fills[hid].append(f"Levels in the sheet: {', '.join(h.levels) or 'blank'}: preview adds "
                              f"{', '.join(lv for lv in LAUNCH_LEVELS if lv not in h.levels)}")
        hooks[hid] = replace(h, **changes)
    for mid in LAUNCH_MAGNETS:
        m = magnets.get(mid)
        if m is None:
            raise SystemExit(f'launch magnet {mid} is not a SALES row in the sheet')
        changes = {'status': 'live'}
        if _levels(m.levels) != m.levels:
            changes['levels'] = _levels(m.levels)
            fills[mid].append(f"Levels in the sheet: {', '.join(m.levels) or 'blank'}: preview adds "
                              f"{', '.join(lv for lv in LAUNCH_LEVELS if lv not in m.levels)}")
        magnets[mid] = replace(m, **changes)
    cfg = with_ticks(replace(base, hooks=hooks, magnets=magnets, warnings=()), LAUNCH_PAIRS)
    return cfg, fills


# ------------------------------------------------------- the real prepare path

class _StubAttio:
    """`email1.prepare`'s only Attio read (`by_ids('companies', ...)`), offline."""

    def by_ids(self, obj, ids):
        assert obj == 'companies'
        return {i: {'values': {'name': [{'value': COMPANY_FULL}]}} for i in ids}


def facts_doc(today: date) -> dict:
    """The sample account's facts in the R1 file shape `facts.load_facts`
    reads (the shape sales_campaigns.exercise_plan_facts_doc writes)."""
    found, expires = today.isoformat(), (today + timedelta(days=2)).isoformat()
    posted = (today - timedelta(days=HIRING['posted_days_ago'])).isoformat()
    lst = (f'https://{DOMAIN}/listings', 'Copy Book sample fixture: not a real listing.')
    hire = (f'https://{DOMAIN}/jobs/leasing-agent', 'Copy Book sample fixture: not a real job post.')

    def row(name, value, src):
        return {'scope': 'account', 'account_id': ACCOUNT_ID, 'domain': DOMAIN, 'name': name,
                'value': str(value), 'source_url': src[0], 'found_at': found, 'expires_at': expires,
                'evidence': src[1]}
    return {'run_id': 'copy-book-sample', 'generated_at': f'{found}T00:00:00Z',
            'facts': [row('listing_category', 'with_days', lst), row('listing_name', LISTING['name'], lst),
                      row('listing_days', LISTING['days'], lst), row('hiring_category', 'hiring', hire),
                      row('hiring_title', HIRING['title'], hire), row('hiring_board', HIRING['board'], hire),
                      row('hiring_posted', posted, hire)]}


def plan_doc(level: str, facts_path: str) -> dict:
    """A one-pick final plan in the real shape (sales_campaigns.exercise_plan_final_plan_doc)."""
    s, (row, name) = SAMPLE[level], CAMPAIGNS[level]
    pick = {'record_id': s['record_id'], 'account_id': ACCOUNT_ID, 'name': s['name'],
            'job_title': s['job_title'], 'email': s['email'], 'verification': 'Verified',
            'level': level, 'persona': s['persona'], 'lane': 'sales', 'channel': 'Email',
            'campaign_row': row, 'campaign_ids': [f'sample-{level}'], 'use_case': 'magnet',
            'use_cases': ['magnet'], 'company_domain': DOMAIN}
    return {'accounts': [{'record_id': ACCOUNT_ID, 'name': COMPANY_FULL, 'domain': DOMAIN,
                          'employee_range': '11-50'}],
            'facts_paths': [facts_path], 'picks': [pick],
            'allocation': {'groups': [{'persona': s['persona'], 'row_ids': [row], 'size': '11-50',
                                       'rows': [{'row': row, 'name': name, 'status': 'Live',
                                                 'quota': 1, 'assigned': 1}]}], 'walk': {}}}


def run_prepare(cfg, hid: str, mid: str, level: str, today: date, tmp: str) -> dict:
    """`email1.prepare` for one sample person and ONE ticked pair, inside
    `tmp`. Returns {prompt, person, stop}. The config holds only this pair's
    tick, so the real `pairs.fit` + `pairs.assign` choose exactly it."""
    work = os.path.join(tmp, f'{hid}x{mid}-{level}'.lower())
    os.makedirs(work)
    yaml_path = os.path.join(work, 'outreach-copy.yaml')
    with open(yaml_path, 'w', encoding='utf-8') as f:
        f.write(oc.dumps(with_ticks(cfg, [(hid, mid)])))
    facts_path = os.path.join(work, 'facts.json')
    with open(facts_path, 'w', encoding='utf-8') as f:
        json.dump(facts_doc(today), f)
    plan_path = os.path.join(work, 'final-plan.json')
    with open(plan_path, 'w', encoding='utf-8') as f:
        json.dump(plan_doc(level, facts_path), f)
    runs = os.path.join(work, 'runs')
    res = email1.prepare(plan_path, batch='copy-book', config_path=yaml_path, today=today.isoformat(),
                         label=f'copy-book-{hid}x{mid}-{level}'.lower(), root=runs, attio=_StubAttio())
    run = res['run']
    state = run.load()
    person = (state.get('people') or {}).get(SAMPLE[level]['record_id'])
    prompt = ''
    if res['prompts']:
        with open(res['prompts'][0], encoding='utf-8') as f:
            # The run lives in a temp dir here; a real run lives under tools/research/runs.
            prompt = f.read().replace(runs + os.sep, 'tools/research/runs/')
    stop = None
    if not person:
        skipped = state.get('skipped') or []
        stop = '; '.join(f"{s['reason']}: {s['detail']}" for s in skipped) or res.get('error') or 'no prompt'
    return {'prompt': prompt, 'person': person, 'stop': stop}
