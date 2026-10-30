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
Since Luka's 2026-10-30 ruling, email 1 is written ONCE per pair on the
sheet's 'Email 1 by pair' tab and code changes nothing but the slots: each
card shows that pair email exactly as written in the sheet and filled for
the sample lead (the real email1.prepare fills it), and a launch pair with no
row is listed under "Missing before go-live".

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

Coupling note: the sheet-row helpers below use outreach_copy's private
_find_header_row, _norm_header, _normalize_magnet_id and _version_canon, so
the copy book reads rows exactly the way the export does. A rename there
breaks this build; test_copy_book.py catches it offline.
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
# Sample facts (2026-10-30 brief): listing_days 35 renders {{listing_age}} as
# '5 weeks'; the hiring title fills {{hiring_role}}.
LISTING = {'name': '2-bed at 412 Oak St', 'days': 35}
HIRING = {'title': 'leasing agent', 'board': 'LinkedIn', 'posted_days_ago': 3}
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
# 'Email 1 by pair': absent from a snapshot taken before the tab existed.
OPTIONAL_KEYS = ('pair_emails',)


# ------------------------------------------------------------------- snapshot

def load_snapshot(path: str) -> tuple[dict, dict]:
    raw = {}
    for key in SNAPSHOT_KEYS:
        with open(os.path.join(path, f'{key}.json'), encoding='utf-8') as f:
            raw[key] = json.load(f)
    for key in OPTIONAL_KEYS:
        path_ = os.path.join(path, f'{key}.json')
        if os.path.isfile(path_):
            with open(path_, encoding='utf-8') as f:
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


def pair_sheet_rows(raw: dict) -> dict:
    """{(hook, magnet): {'row', 'subject', 'body'}} from 'Email 1 by pair',
    the cells VERBATIM (the export's own header and id rules); {} when the
    snapshot has no such tab."""
    rows = raw.get('pair_emails') or []
    h = oc._find_pair_header(rows)
    if h is None:
        return {}
    headers = [oc._norm_header(c) for c in rows[h]]
    col = {f: headers.index(n) for f, n in oc.PAIR_EMAILS_FIELDS.items() if n in headers}
    if len(col) != len(oc.PAIR_EMAILS_FIELDS):
        return {}
    out: dict = {}

    def cell(row, f):
        return str(row[col[f]]) if col[f] < len(row) and row[col[f]] is not None else ''
    for i, row in enumerate(rows[h + 1:], start=h + 2):
        key = (cell(row, 'hook').strip().upper(), oc._normalize_magnet_id(cell(row, 'magnet').strip()))
        if key[0] and key[1] and key not in out:
            out[key] = {'row': i, 'subject': cell(row, 'subject'), 'body': cell(row, 'body')}
    return out


def _set_cell(row: list, j: int, value: str) -> None:
    while len(row) <= j:
        row.append('')
    row[j] = value


def overlay(raw: dict, *, statuses: dict, ticks=(), untick_others: bool = False,
            cells: dict | None = None) -> dict:
    """A deep copy of the raw rows with some Status cells and Hook x magnet
    ticks changed (the sheet itself is never touched). `statuses` maps
    ('hooks'|'magnets', id) -> status text, or a callable(tab, id, old) ->
    new status text. `cells` maps ('hooks'|'magnets', id) -> {header: text}."""
    out = json.loads(json.dumps(raw))
    for tab in ('hooks', 'magnets'):
        rows = out[tab]
        h = oc._find_header_row(rows)
        headers = [oc._norm_header(c) for c in rows[h]]
        col = headers.index('status')
        for row in rows[h + 1:]:
            rid = _rid(tab, row[0] if row else '')
            if not rid:
                continue
            old = str(row[col]) if col < len(row) else ''
            new = statuses(tab, rid, old) if callable(statuses) else statuses.get((tab, rid))
            if new is not None:
                _set_cell(row, col, new)
            for name, text in ((cells or {}).get((tab, rid)) or {}).items():
                _set_cell(row, headers.index(name), text)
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
    # A blank Signal hides the rules that hang on it (a listing hook needs
    # listing_days in Criteria). Run again with the ruled Signal filled in and
    # add what that run finds, so fixing the listed gaps leaves none behind.
    ruled = {('hooks', h): {'signal': s} for h, s in LAUNCH_SIGNAL.items()
             if h in rows['hooks'] and not rows['hooks'][h]['cells'].get('signal', '').strip()}
    if ruled:
        _, more = oc.build(overlay(raw, statuses=statuses, ticks=LAUNCH_PAIRS, cells=ruled),
                           '1970-01-01T00:00:00Z')
        seen = {str(p) for p in problems}
        problems = list(problems) + [p for p in more if str(p) not in seen]
    by_row = {('Hooks', rows['hooks'][h]['row']): h for h in LAUNCH_HOOKS if h in rows['hooks']}
    by_row.update({('Lead magnets', rows['magnets'][m]['row']): m
                   for m in LAUNCH_MAGNETS if m in rows['magnets']})
    out: dict = {k: [] for k in LAUNCH_HOOKS + LAUNCH_MAGNETS}
    out['matrix'], out['other'], out['pairs'] = [], [], []
    for p in problems:
        key = by_row.get((p.tab, p.row))
        if key:
            out[key].append(p)
        elif p.tab == 'Hook x magnet':
            out['matrix'].append(p)
        elif p.tab == oc.PAIR_EMAILS_TAB and p.code != 'oc:pair_email_missing':
            out['pairs'].append(p)   # a missing pair row is counted per launch pair in collect()
    return {'ok': cfg is not None, 'groups': out,
            'errors': sum(1 for p in problems if p.severity == 'error' and p.code != 'oc:pair_email_missing')}


# ------------------------------------------------------------- preview config

def _version(cfg) -> str:
    """The version `oc.loads` recomputes (so `email1.prepare`'s own `oc.load`
    accepts the preview file)."""
    canon = oc._version_canon(cfg.hooks, cfg.magnets, cfg.assets, cfg.ticks, cfg.email_1_frame,
                              pair_emails=cfg.pair_emails)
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


# ------------------------------------------------------------ the three emails

def _person_record(level: str) -> dict:
    s = SAMPLE[level]
    return {'values': {'name': [{'first_name': s['first'], 'last_name': s['last'], 'full_name': s['name']}]}}


def sequence(person: dict, level: str) -> dict:
    """Emails 1-3 for the sample person. Email 1 = the pair email with its
    slots filled by prepare when the pair has one (final: nobody edits it),
    else the sheet's frame BEFORE the writer edits it (`email1.assemble` with
    the hook's Example and the magnet's Copy); emails 2-3 = the magnet's
    templates; all filled by `sales_send.build_send_vars` from
    `review.fill_values`, the way review render fills them."""
    company = {'values': {'name': [{'value': COMPANY_FULL}]}}
    values = review.fill_values(_person_record(level), company, person.get('values'))
    body = email1.assemble(person, person['hook_example'], person['magnet_copy'])
    sv, unfilled = sales_send.build_send_vars(
        campaign_name=person['campaign_name'], hook_id=person['hook_id'], magnet_id=person['magnet_id'],
        config_version=person['config_version'], batch='copy-book', subject_1=person['subject_1'],
        email_1=body, email_2_template=person['email_2_template'],
        email_3_template=person['email_3_template'], values=values)
    subject = sv['subject_1']
    mails = [{'day': 0, 'step': 'Email 1', 'subject': subject, 'body': sv['email_1'], 'problems': []},
             {'day': 3, 'step': 'Email 2', 'subject': f'Re: {subject}', 'body': sv['email_2'],
              'problems': sales_send.followup_problems(sv['email_2'])},
             {'day': 8, 'step': 'Email 3', 'subject': f'Re: {subject}', 'body': sv['email_3'],
              'problems': sales_send.followup_problems(sv['email_3'])}]
    return {'mails': mails, 'unfilled': unfilled, 'campaign': person['campaign_name']}


# ---------------------------------------------------------------- reply agent

def _moment(today: date) -> datetime:
    return datetime(today.year, today.month, today.day, 15, 0, tzinfo=timezone.utc)


def reply_section(cfg, hid: str, mid: str, level: str, today: date, rec: dict | None = None) -> str:
    """The magnet section `reply_agent._magnet_reply` adds to a magnet
    thread's prompt: `magnet_context.block`, `MAGNET_EXTRA` and, for a link
    magnet, `magnet_link_rule` (joined the way `_magnet_reply` joins them;
    no writer note, no pointer extra). `rec` None = their first reply."""
    hook, magnet = cfg.hook(hid), cfg.magnet(mid)
    due, by = ra.LeadMagnets._magnet_dates_for(None, _moment(today))
    ref = {'hook_id': hid, 'magnet_id': mid, 'config_version': cfg.version, 'source': 'enrollment'}
    block = mc.block(ref, magnet, hook, level=level, deliver_by=(rec or {}).get('deliver_by') or by,
                     status_line=ra.magnet_status_line(rec), assets=cfg.assets, today=today.isoformat())
    if rec is not None:
        return block
    links = ra.magnet_reply_links(magnet)
    return '\n\n'.join(p for p in (block, mc.MAGNET_EXTRA, ra.magnet_link_rule(links)) if p)


def delivery_prompt(cfg, hid: str, mid: str, level: str, today: date) -> dict:
    """A magnet with no link in its Reply context: after the yes, the chase
    drafts the day-3 delivery email (`_magnet_delivery_turn`): the magnet
    block of a registered yes plus `magnet_delivery_brief`, under
    `chase.MAGNET_DELIVERY_INSTRUCTIONS`."""
    magnet = cfg.magnet(mid)
    due, by = ra.LeadMagnets._magnet_dates_for(None, _moment(today))
    rec = {'id': mid, 'name': magnet.name, 'status': 'needed', 'yes_at': _moment(today).isoformat(),
           'draft_due': due, 'deliver_by': by}
    extra = '\n\n'.join(p for p in (reply_section(cfg, hid, mid, level, today, rec),
                                     ra.magnet_delivery_brief(rec, None)) if p)
    return {'extra': extra, 'instructions': chase.MAGNET_DELIVERY_INSTRUCTIONS, 'draft_due': due,
            'deliver_by': by, 'slot': chase.MAGNET_SLOT}


def full_reply_prompt(cfg, card: dict, today: date) -> dict:
    """The whole reply-agent prompt for one sample reply on one card
    (`reply_agent.build_messages` with the arguments `_magnet_reply` passes)."""
    hid, mid, level = card['hook'], card['magnet'], card['level']
    s = SAMPLE[level]
    directory = ra.context_dir()
    assets = ra.LeadMagnets._magnet_assets(SimpleNamespace(config=SimpleNamespace(
        assets=ra.load_assets(directory))))
    lead = {'source': 'sample', 'person': {'name': s['name'], 'job_title': s['job_title'],
                                           'email_addresses': s['email']},
            'company': {'name': COMPANY_FULL, 'domains': DOMAIN}}
    first = card['sequence']['mails'][0]
    thread = [{'who': 'us', 'time': f'{today.isoformat()} 14:00 UTC', 'subject': first['subject'],
               'text': first['body']}]
    messages = ra.build_messages(
        pack=ra.load_pack(directory, 'sales'), assets=assets, lane='sales',
        asset=ra.lane_asset('sales', assets), campaign_name=CAMPAIGNS[level][1], lead=lead,
        thread=thread, reply_text=SAMPLE_REPLY, reply_class=None, now=_moment(today),
        availability=ra.MAGNET_AVAILABILITY, tour_video='', instructions=ra.MAGNET_INSTRUCTIONS,
        extra=reply_section(cfg, hid, mid, level, today), companies=ra.turn_companies(None, None, lead))
    return {'pair': f'{hid}x{mid}', 'level': level, 'reply': SAMPLE_REPLY,
            'system': messages[0]['content'], 'user': messages[1]['content']}


# ------------------------------------------------------------------ extracts

def between(text: str, start: str, ends: tuple) -> str:
    """The lines of `text` from the first line starting with `start` up to
    (not including) the first later line starting with any of `ends`."""
    lines, out, on = text.split('\n'), [], False
    for line in lines:
        if not on and line.startswith(start):
            on = True
        elif on and any(line.startswith(e) for e in ends):
            break
        if on:
            out.append(line)
    return '\n'.join(out).rstrip()


def hook_writer_text(prompt: str, hid: str) -> str:
    """The hook's own lines of a real writer prompt's person block."""
    head = between(prompt, f'- hook {hid} ', ('- signal facts',))
    example = between(prompt, "- the hook's Example", ("- the magnet's Copy",))
    subject = between(prompt, '> Subject:', ('>',))
    return '\n'.join(p for p in (head, example, '(email subject, from the hook)', subject) if p)


def magnet_writer_text(prompt: str, mid: str) -> str:
    """The magnet's own lines of a real writer prompt's person block."""
    head = between(prompt, f'- magnet {mid} ', ("- the hook's Example",))
    copy_ = between(prompt, "- the magnet's Copy", ('- the email as it arrives',))
    return '\n'.join(p for p in (head, copy_) if p)


def line_of(block: str, start: str) -> str:
    return next((ln for ln in block.split('\n') if ln.startswith(start)), '')


# ------------------------------------------------------------------- collect

def collect(snapshot: str, today: date) -> dict:
    """Everything the page shows, as plain data."""
    raw, meta = load_snapshot(snapshot)
    rows = {t: sheet_rows(raw, t) for t in ('hooks', 'magnets', 'assets')}
    strict = launch_problems(raw, rows)
    cfg, fills = preview_config(raw, rows)
    ticked = sheet_ticks(raw)
    pair_rows = pair_sheet_rows(raw)
    pair_missing = [(h, m) for h, m in LAUNCH_PAIRS if cfg.pair_email(h, m) is None]
    strict['pair_missing'] = [f'{h}xM{m}' for h, m in pair_missing]
    strict['errors'] += len(pair_missing)
    tmp = tempfile.mkdtemp(prefix='copy-book-')
    cards = []
    try:
        for hid, mid in LAUNCH_PAIRS:
            for level in LAUNCH_LEVELS:
                got = run_prepare(cfg, hid, mid, level, today, tmp)
                card = {'hook': hid, 'magnet': mid, 'level': level, 'key': f'{hid}x{mid}',
                        'id': f'card-{hid}x{mid}-{level}', 'sample': SAMPLE[level],
                        'stop': got['stop'], 'prompt': got['prompt'],
                        'reply': reply_section(cfg, hid, mid, level, today)}
                card['sequence'] = sequence(got['person'], level) if got['person'] else None
                pe = cfg.pair_email(hid, mid)
                card['pair'] = None if pe is None else {
                    'tab': oc.PAIR_EMAILS_TAB, 'row': (pair_rows.get((hid, mid)) or {}).get('row'),
                    'sheet_subject': (pair_rows.get((hid, mid)) or {}).get('subject', pe['subject']),
                    'sheet_body': (pair_rows.get((hid, mid)) or {}).get('body', pe['body']),
                    'slots': (got['person'] or {}).get('slots') or {}}
                card['pair_missing'] = pe is None
                cards.append(card)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    def first_card(pred):
        return next((c for c in cards if pred(c) and c['prompt']), None)

    hooks = []
    for hid in LAUNCH_HOOKS:
        h = cfg.hook(hid)
        c = first_card(lambda c: c['hook'] == hid)
        block = c['reply'] if c else ''
        hooks.append({'id': hid, 'name': h.name, 'row': rows['hooks'][hid]['row'],
                      'cells': rows['hooks'][hid]['cells'], 'ruling': RULINGS.get(hid, ''),
                      'problems': strict['groups'][hid], 'fills': fills[hid],
                      'writer': hook_writer_text(c['prompt'], hid) if c else '',
                      'reply': line_of(block, f'Hook {hid} '), 'reply_pair': f"{c['key']} {c['level']}" if c else '',
                      'from_card': c['id'] if c else ''})
    magnets = []
    for mid in LAUNCH_MAGNETS:
        m = cfg.magnet(mid)
        c = first_card(lambda c: c['magnet'] == mid)
        links = ra.magnet_reply_links(m)
        magnets.append({
            'id': mid, 'name': m.name, 'row': rows['magnets'][mid]['row'],
            'cells': rows['magnets'][mid]['cells'], 'ruling': RULINGS.get(mid, ''),
            'problems': strict['groups'][mid], 'fills': fills[mid],
            'writer': magnet_writer_text(c['prompt'], mid) if c else '',
            'reply': c['reply'] if c else '', 'reply_pair': f"{c['key']} {c['level']}" if c else '',
            'links': links, 'link_rule': ra.magnet_link_rule(links),
            'delivery': None if links or not c else delivery_prompt(cfg, c['hook'], mid, 'L4', today),
            'assets': [cfg.assets[a] for a in m.assets if a in cfg.assets], 'from_card': c['id'] if c else ''})
    sample_card = next((c for c in cards if (c['hook'], c['magnet'], c['level']) == SAMPLE_REPLY_PAIR
                        and c['sequence']), None) or next((c for c in cards if c['sequence']), None)
    reading = []
    for path in ('.claude/skills/human-copy/SKILL.md', oc.CONTRACT_DOC):
        try:
            with open(os.path.join(REPO, path), encoding='utf-8') as f:
                reading.append({'path': path, 'text': f.read()})
        except OSError:
            reading.append({'path': path, 'text': '(not found in this checkout)'})
    return {
        'meta': meta, 'today': today.isoformat(), 'version': cfg.version,
        'built_at': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
        'hooks': hooks, 'magnets': magnets, 'cards': cards, 'ticked': ticked,
        'statuses': {**{h: rows['hooks'][h]['cells'].get('status', '') for h in LAUNCH_HOOKS},
                     **{m: rows['magnets'][m]['cells'].get('status', '') for m in LAUNCH_MAGNETS}},
        'strict': strict, 'reading': reading,
        'sample_reply': full_reply_prompt(cfg, sample_card, today) if sample_card else None,
        'skills_line': email1.SKILLS_LINE, 'writer_task': email1.WRITER_TASK,
        'pair_tab': 'pair_emails' in raw, 'sample_facts': {'listing': LISTING, 'hiring': HIRING},
    }


# ---------------------------------------------------------------------- main

def build_page(snapshot: str, today: date) -> tuple[str, dict]:
    sys.path.insert(0, HERE)
    import render  # this directory's renderer
    data = collect(snapshot, today)
    html = render.page(data, launch_pairs=LAUNCH_PAIRS, hook_spec=HOOK_FIELDS, magnet_spec=MAGNET_FIELDS,
                       launch_levels=LAUNCH_LEVELS)
    return html, data


def _arg(argv: list, flag: str, default):
    if flag in argv:
        i = argv.index(flag)
        value = argv[i + 1]
        del argv[i:i + 2]
        return value
    return default


def main(argv: list[str]) -> int:
    argv = list(argv)
    out = _arg(argv, '--out', os.path.join(HERE, 'copy-book.html'))
    today = date.fromisoformat(_arg(argv, '--today', datetime.now(timezone.utc).date().isoformat()))
    if len(argv) != 1:
        print('usage: build.py <snapshot dir> [--out FILE] [--today YYYY-MM-DD]', file=sys.stderr)
        return 2
    html, data = build_page(argv[0], today)
    with open(out, 'w', encoding='utf-8') as f:
        f.write(html)
    cards = data['cards']
    stops = [c['id'] for c in cards if c['stop']]
    print(f"copy book {out} · {len(html.encode('utf-8')):,} bytes · config {data['version']} · hooks {len(data['hooks'])} · "
          f"magnets {len(data['magnets'])} · email cards {len(cards)} · writer prompts "
          f"{sum(1 for c in cards if c['prompt'])} · reply sections {sum(1 for c in cards if c['reply'])} · "
          f"stops {len(stops)}{' ' + ', '.join(stops) if stops else ''} · blocking errors {data['strict']['errors']} · "
          f"pair emails {len(LAUNCH_PAIRS) - len(data['strict']['pair_missing'])}/{len(LAUNCH_PAIRS)}")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
