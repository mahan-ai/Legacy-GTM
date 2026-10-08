"""
The day's one Slack summary of the operator loop (WP-D), built ONLY from the
run reports that day's loop left on disk — never from an agent's memory of
what it did, because the reports are the ledgered truth and the memory is not.

    python3 -m tools.planner.summary --date 2026-10-05 --label dry-1005
    python3 -m tools.planner.summary --date 2026-10-05 --label dry-1005 --post
    python3 -m tools.planner.summary --date 2026-10-05     # every loop that day, dry

Without `--label` it is a read-only look at the day: one summary per loop
label that left batch files on that date, and an empty day is an answer
(exit 0), not an error. With `--label` (how the loop calls it) a label that
left nothing is an error, because the loop just ran under that name.
`--post` needs `--label`: the day's one message is for the run it names.

Dry by default: it prints the text. Only `--post` sends it (chat.postMessage
with SLACK_BOT_TOKEN to SLACK_ALERTS_CHANNEL), and Slack's body `ok` is the
only delivery truth. The summary is itself a ledgered run: every report file
it found arrives at the `reports` stage and passes or stops with a reason,
and it persists its own report to `tools/planner/runs/<date>-loop-<label>-
summary.json` (the date prefix is the day the summary ran, which is the loop
day in normal use).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass

from tools.ingest.ledger import Ledger
from tools.ingest import report as report_mod
from tools.ingest.report import _slugify, now_iso, write_report
from tools.linkedin.daily import notify_slack

from .models import STATUS_ARCHIVED, STATUS_PLANNING, parse_status
from .sheet import (
    CAMPAIGNS_RANGE, EMAIL_ID_HEADERS, FixtureSheet, GsheetsCLI, SheetError, _norm_header,
)

# Own closed vocabulary: reasons.py belongs to WP-C, and the summary's stops
# are about report files, not people, so they never mix with plan reasons.
STAGES = ('reports', 'post')
REASONS = {
    'reports': frozenset({'summary:unreadable', 'summary:unknown_kind', 'summary:superseded'}),
    'post': frozenset({'summary:post_failed'}),
}
FLAGS = {
    'reports': frozenset({'summary:report_unbalanced'}),
    'post': frozenset(),
}

TOOLS = ('planner', 'finder', 'ingest', 'research')
# Kinds where a re-run of the same step writes `-2`, `-3`...: only the newest
# counts, or a re-run day would report its pushes and spend twice.
DEDUPED_KINDS = frozenset({'plan', 'find', 'contact', 'contact_run', 'bank', 'dispatch', 'review'})
PERSONA_ORDER = ('C-suite', 'Head of leasing', 'Head of operations',
                 'Leasing manager', 'Leasing agent')
NO_CAMPAIGN = '(no campaign)'
FOUND = ('found_verified', 'found_catch_all')
FAILED = ('not_found', 'invalid', 'catch_all_cap')
ERRORS = ('api_error',)

# (tool, compiled pattern, kind, step group or literal). Order matters within
# a tool: the first full match wins.
_B = r'b(\d+)'
_PATTERNS = {
    'planner': [
        # f<k> (a re-plan with --facts after a listing research round)
        # joined the loop with research-driven allocation (2026-10-05).
        (re.compile(_B + r'-(p[1-3]|f\d+|r[1-4]|final)(-\d+)?\.json'), 'plan'),
        (re.compile(_B + r'-picks\.json'), 'picks'),
        (re.compile(_B + r'-(.+)\.json'), 'plan_artifact'),
    ],
    'finder': [
        (re.compile(_B + r'-find-(.+)-(?:people|accounts)\.csv'), 'find_csv'),
        (re.compile(_B + r'-find-(.+?)(-\d+)?\.json'), 'find'),
        (re.compile(_B + r'-people\.csv'), 'people_csv'),
        (re.compile(_B + r'-accounts\.csv'), 'accounts_csv'),
        (re.compile(_B + r'-(c[1-4])-contact(-\d+)?\.json'), 'contact'),
        (re.compile(_B + r'-(c[1-4])(-\d+)?\.json'), 'contact_run'),
    ],
    'ingest': [
        (re.compile(_B + r'-bank(-\d+)?\.json'), 'bank'),
        (re.compile(_B + r'-dispatch(-\d+)?\.json'), 'dispatch'),
        (re.compile(_B + r'-review(-\d+)?\.json'), 'review'),
    ],
    'research': [
        (re.compile(_B + r'(-.+)?\.json'), 'research'),
    ],
}
_OWN_SUMMARY = re.compile(r'summary(-\d+)?\.json')


@dataclass(frozen=True)
class Input:
    """One report file the loop left behind; its ledger identity is
    `tool/name`, stable across re-runs of the summary."""
    tool: str
    name: str
    path: str
    kind: str
    batch: int | None
    step: str
    dup: int

    @property
    def ledger_id(self) -> str:
        return f'{self.tool}/{self.name}'


# ------------------------------------------------------------------- inputs

def classify(tool: str, name: str, date: str, label: str) -> tuple[str, int | None, str, int] | None:
    """`(kind, batch, step, dup)` for a file of this day's loop, or None when
    it is not one (other day, other label, not json/csv, our own summary)."""
    prefix = f'{date}-loop-{_slugify(label)}-'
    if not name.startswith(prefix) or not name.endswith(('.json', '.csv')):
        return None
    rest = name[len(prefix):]
    if _OWN_SUMMARY.fullmatch(rest):
        return None
    for pattern, kind in _PATTERNS.get(tool, []):
        m = pattern.fullmatch(rest)
        if not m:
            continue
        groups = m.groups()
        batch = int(groups[0])
        step, dup = '', 0
        for g in groups[1:]:
            if g is None:
                continue
            if re.fullmatch(r'-\d+', g):
                dup = int(g[1:])
            else:
                step = g.lstrip('-')
        return kind, batch, step, dup
    return 'unknown', None, '', 0


def load_inputs(date: str, label: str) -> list[Input]:
    """Every file of this day's loop across the four tools' runs dirs, read
    through `runs_dir` so the test seam redirects it. Directories (research
    prompt folders) are skipped."""
    out: list[Input] = []
    for tool in TOOLS:
        directory = report_mod.runs_dir(tool)
        if not os.path.isdir(directory):
            continue
        for name in sorted(os.listdir(directory)):
            path = os.path.join(directory, name)
            if not os.path.isfile(path):
                continue
            c = classify(tool, name, date, label)
            if c is not None:
                out.append(Input(tool, name, path, *c))
    return out


def day_labels(date: str) -> list[str]:
    """The loop labels that left batch files on `date`, found from the file
    names (`<date>-loop-<label>-b<n>...`), so `--date` alone can show the
    day without the caller knowing which loops ran."""
    pattern = re.compile(re.escape(date) + r'-loop-([a-z0-9][a-z0-9-]*?)-b\d+[-.]')
    labels: set[str] = set()
    for tool in TOOLS:
        directory = report_mod.runs_dir(tool)
        if not os.path.isdir(directory):
            continue
        for name in os.listdir(directory):
            m = pattern.match(name)
            if m and _is_input(tool, name, date, m.group(1)):
                labels.add(m.group(1))
    return sorted(labels)


def _is_input(tool: str, name: str, date: str, label: str) -> bool:
    """Whether this one file is a known-shaped input of `label`'s loop."""
    c = classify(tool, name, date, label)
    return c is not None and c[0] != 'unknown'


def _parse(inp: Input):
    with open(inp.path, newline='' if inp.name.endswith('.csv') else None, encoding='utf-8') as f:
        if inp.name.endswith('.csv'):
            return list(csv.DictReader(f))
        return json.load(f)


def ledger_inputs(ledger: Ledger, inputs: list[Input]) -> dict[str, object]:
    """Runs the `reports` stage; returns `{ledger_id: parsed doc}` for the
    rows that passed. Superseded and unknown files are never parsed."""
    stage = ledger.stage('reports', input='run reports')
    stage.arrive(inputs)
    newest: dict[tuple, Input] = {}
    for inp in inputs:
        if inp.kind in DEDUPED_KINDS:
            key = (inp.kind, inp.batch, inp.step)
            if key not in newest or inp.dup > newest[key].dup:
                newest[key] = inp
    docs: dict[str, object] = {}
    for inp in inputs:
        if inp.kind == 'unknown':
            stage.stop(inp, 'summary:unknown_kind')
            continue
        kept = newest.get((inp.kind, inp.batch, inp.step))
        if kept is not None and kept is not inp:
            stage.stop(inp, 'summary:superseded', kept.name)
            continue
        try:
            doc = _parse(inp)
        except (OSError, ValueError, UnicodeDecodeError, csv.Error) as e:
            stage.stop(inp, 'summary:unreadable', type(e).__name__)
            continue
        stage.pass_on(inp)
        if isinstance(doc, dict) and doc.get('balanced') is False:
            stage.flag(inp, 'summary:report_unbalanced', str(doc.get('run_id') or inp.name))
        docs[inp.ledger_id] = doc
    return docs


# ------------------------------------------------------------------- metrics

def _int(value) -> int:
    try:
        return int(str(value).strip() or 0)
    except ValueError:
        return 0


def _num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def accounts_searched(rows: list[dict]) -> tuple[int, int]:
    """Distinct accounts searched (record id, domain when blank) and how many
    of them found nobody. A repeat of an account keeps its best count."""
    found: dict[str, int] = {}
    for r in rows:
        key = (r.get('record_id') or '').strip() or (r.get('company_domain') or '').strip()
        if not key:
            continue
        found[key] = max(found.get(key, 0), _int(r.get('people_found')))
    return len(found), sum(1 for n in found.values() if n == 0)


def banked_by_persona(people_rows: list[dict], bank_doc: dict) -> tuple[Counter, str]:
    """A people-CSV row is banked when no ingest stage but `queue` stopped
    it: `queue` only declines to queue a person without a verified email,
    which is the expected state of a freshly banked persona (C2)."""
    stopped = {s.get('id') for stg in bank_doc.get('stages', []) if stg.get('name') != 'queue'
               for s in stg.get('stopped', [])}
    counts: Counter = Counter()
    for i, row in enumerate(people_rows):
        if f'row:{i}' not in stopped:
            counts[(row.get('persona') or '').strip() or 'unlabelled'] += 1
    return counts, 'banked' if bank_doc.get('applied') else 'would bank'


def _level_rank(level) -> int:
    m = re.fullmatch(r'L([1-9])', str(level or '').strip().upper())
    return int(m.group(1)) if m else 0


_WHATIF_ID = re.compile(r'whatif-row-(\d+)')


def _pick_ids(pick: dict) -> list[str]:
    """The pick's campaign ids: C3's `campaign_ids` (a one-item list), else
    the older single `campaign_id`; both shapes occur in plan files."""
    ids = pick.get('campaign_ids')
    if ids is None or ids == []:
        ids = pick.get('campaign_id') or []
    if isinstance(ids, str):
        ids = [ids]
    return [str(i).strip() for i in ids if str(i or '').strip()]


def _pick_key(pick: dict, shares: dict) -> str:
    """The Campaigns-tab row a pick went to: its name, else its sheet row
    (`campaign_row`, or the row in a what-if placeholder id
    `whatif-row-<n>`), else its campaign id."""
    if pick.get('campaign_name'):
        return pick['campaign_name']
    ids = _pick_ids(pick)
    rows = [pick.get('campaign_row')]
    rows += [m.group(1) for m in (_WHATIF_ID.fullmatch(i) for i in ids) if m]
    for n in rows:
        row = shares.get(f'row:{n}') if n not in (None, '') else None
        if row:
            return row['name']
    if not ids:
        return NO_CAMPAIGN
    row = shares.get(ids[0])
    return row['name'] if row else ids[0]


def picks_by_campaign(picks_docs: list[dict], shares: dict) -> tuple[list[dict], int]:
    """Picks per campaign row next to that row's `Share %`, so a reader sees
    at a glance whether the day's split followed the sheet. Every Live and
    Planning row shows, even at zero picks."""
    picks = [p for doc in picks_docs for p in (doc.get('picks') or []) if isinstance(p, dict)]
    still = sum(1 for p in picks if p.get('needs_contact') is True)
    groups: dict[str, dict] = {}
    for p in picks:
        key = _pick_key(p, shares)
        level = str(p.get('level') or p.get('target_level') or '').strip().upper() or None
        g = groups.setdefault(key, {'key': key, 'level': level, 'picks': 0,
                                    'channel': p.get('channel') or 'Email'})
        g['picks'] += 1
    for row in shares.values():
        groups.setdefault(row['name'], {'key': row['name'], 'level': row['level'] or None,
                                        'picks': 0, 'channel': row.get('channel') or 'Email'})
    # Share % applies within each channel (2026-10-08), so "% of level" is
    # of that level on that channel.
    per_level = Counter()
    for g in groups.values():
        per_level[(g['channel'], g['level'])] += g['picks']
    rows = []
    for g in groups.values():
        row = shares.get(g['key']) if g['key'] != NO_CAMPAIGN else None
        total = per_level[(g['channel'], g['level'])]
        rows.append({
            'key': g['key'],
            'name': row['name'] if row else g['key'],
            'status': row['status'] if row else None,
            'level': g['level'],
            'channel': g['channel'],
            'picks': g['picks'],
            'pct_of_level': int(round(g['picks'] * 100 / total)) if total else 0,
            'share': row['share'] if row else None,
        })
    rows.sort(key=lambda r: (r['key'] == NO_CAMPAIGN, -_level_rank(r['level']),
                             -(r['share'] if r['share'] is not None else -1), r['name']))
    return rows, still


def picks_by_channel(picks_docs: list[dict]) -> dict[str, int]:
    """Picks per channel (Luka, 2026-10-08: email and LinkedIn in parallel,
    split by the daily totals); both channels always listed."""
    out = {'Email': 0, 'LinkedIn': 0}
    for doc in picks_docs:
        for p in doc.get('picks') or []:
            if isinstance(p, dict):
                ch = p.get('channel') or 'Email'
                out[ch] = out.get(ch, 0) + 1
    return out


# Luka, 2026-10-06: "whenever we run the batches i want an update in tables
# like this at the end." Every summary ends with these two tables.
LISTING_GROUPS = (('with_days', '1 · Listing with days'),
                  ('no_days', '2 · Listing, no days'),
                  ('none', '3 · No listing of their own (goes to content)'))
NOT_RESEARCHED = 'Not researched'
_LEVEL_LABEL = {'L4': 'C-suite', 'L3': 'L3', 'L2': 'L2', 'L1': 'L1'}
_SALES_VERSION = {'slow-listing': 'with days', 'listing-named': 'no days'}


def listing_groups(research_docs: list, needed_docs: list) -> list[tuple[str, int]]:
    """Accounts per listing category, from the day's `listings ingest`
    reports (an account researched twice counts once, its latest category),
    plus the accounts a plan said need listing facts that no research
    answered."""
    category: dict[str, str] = {}
    for doc in research_docs:
        rep = doc.get('report') if isinstance(doc, dict) else None
        if not isinstance(rep, dict) or 'by_category' not in rep:
            continue
        for a in rep.get('accounts') or []:
            if isinstance(a, dict) and a.get('account_id') and a.get('category'):
                category[a['account_id']] = a['category']
    needed = {e.get('account_id') for doc in needed_docs if isinstance(doc, list)
              for e in doc if isinstance(e, dict) and e.get('account_id')}
    counts = Counter(category.values())
    rows = [(label, counts.get(key, 0)) for key, label in LISTING_GROUPS]
    missing = len(needed - set(category))
    if missing:
        rows.append((NOT_RESEARCHED, missing))
    return rows


def campaign_label(name: str, level: str | None) -> str:
    """'C-suite sales · with days', 'L3 sales slow-listing', 'L2 content'."""
    tokens = [t for t in (name or '').split('/') if t]
    approach, angle = (tokens[0], tokens[-1]) if tokens else ('', '')
    who = _LEVEL_LABEL.get((level or '').upper(), level or '?')
    if approach != 'sales':
        return f'{who} {approach}'
    if who == 'C-suite' and angle in _SALES_VERSION:
        return f'C-suite sales · {_SALES_VERSION[angle]}'
    return f'{who} sales {angle}'


def plan_table(picks_docs: list[dict], shares: dict) -> tuple[int, int, list[tuple[str, int]]]:
    """(people, accounts, [(campaign label, people)]) with every Live and
    Planning row in Campaigns-tab order, zero rows included; picks on no
    known row land on a last 'No campaign' line."""
    picks = [p for doc in picks_docs for p in (doc.get('picks') or []) if isinstance(p, dict)]
    by_key = Counter(_pick_key(p, shares) for p in picks)
    rows, seen = [], set()
    for key in sorted((k for k in shares if k.startswith('row:')), key=lambda k: int(k[4:])):
        row = shares[key]
        if row['name'] in seen:
            continue
        seen.add(row['name'])
        rows.append((campaign_label(row['name'], row['level']), by_key.pop(row['name'], 0)))
    leftover = sum(by_key.values())
    if leftover:
        rows.append(('No campaign', leftover))
    accounts = len({p.get('account_id') for p in picks if p.get('account_id')})
    return len(picks), accounts, rows


_STEP_RANK = {'final': 99}


def _final_plans(plan_inputs: list) -> list[dict]:
    """One plan report per batch: its `final` step, else its latest step."""
    best: dict = {}
    for inp, doc in plan_inputs:
        if not isinstance(doc, dict):
            continue
        rank = (_STEP_RANK.get(inp.step, 0), inp.step or '', inp.dup)
        if inp.batch not in best or rank > best[inp.batch][0]:
            best[inp.batch] = (rank, doc)
    return [doc for _, doc in best.values()]


def share_check(plan_docs: list[dict], shares: dict) -> tuple[list[dict], list[str]]:
    """Luka, 2026-10-06: "please tell me for the people if that fits the
    share per campaign". Per Live/Planning row in tab order: target share,
    allotted (the allocator's quota), final (where the fallback walk landed
    people) and final % of the level; then one line per gap: rounding of a
    small level, a chain fallback (the head's share covers its chain), or
    people no row fit (`fill:no_row_fits`). Reads `report.allocation` of
    each batch's final plan; empty when no plan carries it."""
    quota, landed, from_head, size = Counter(), Counter(), Counter(), Counter()
    rounding: list[str] = []
    seen_any = False
    for doc in plan_docs:
        alloc = (doc.get('report') or {}).get('allocation') if isinstance(doc, dict) else None
        if not isinstance(alloc, dict):
            continue
        seen_any = True
        for g in alloc.get('groups') or []:
            for r in g.get('rows') or []:
                quota[r['name']] += r.get('quota') or 0
                exact = (r.get('share') or 0) * (g.get('size') or 0) / 100
                got_pct = (r.get('quota') or 0) * 100 / g['size'] if g.get('size') else 0
                if g.get('size') and abs(got_pct - (r.get('share') or 0)) >= 5:
                    rounding.append(f"{g.get('persona')}: {g.get('size')} people, "
                                    f"{r.get('share'):g}% of them is {exact:.1f}, rounded to "
                                    f"{r.get('quota')} on {campaign_label(r['name'], shares.get(r['name'], {}).get('level'))}")
        walk = alloc.get('walk') or {}
        if walk.get('landed'):
            for w in walk['landed']:
                landed[w['row']] += w['count']
                from_head[(w['head'], w['row'])] += w['count']
        else:
            for g in alloc.get('groups') or []:
                for r in g.get('rows') or []:
                    landed[r['name']] += r.get('assigned') or 0
                    from_head[(r['name'], r['name'])] += r.get('assigned') or 0
    if not seen_any:
        return [], []
    rows, seen = [], set()
    for key in sorted((k for k in shares if k.startswith('row:')), key=lambda k: int(k[4:])):
        row = shares[key]
        if row['name'] in seen:
            continue
        seen.add(row['name'])
        channel = row.get('channel') or 'Email'
        label = campaign_label(row['name'], row['level'])
        rows.append({'name': row['name'], 'level': row['level'], 'channel': channel,
                     'label': f'{label} · LinkedIn' if channel == 'LinkedIn' else label,
                     'share': row['share'],
                     'allotted': quota[row['name']], 'final': landed[row['name']]})
    # Share % applies within each channel (2026-10-08).
    per_level = Counter()
    for r in rows:
        per_level[(r['channel'], r['level'])] += r['final']
    for r in rows:
        total = per_level[(r['channel'], r['level'])]
        r['final_pct'] = int(round(r['final'] * 100 / total)) if total else 0
    gaps = list(dict.fromkeys(rounding))
    for head in [r['name'] for r in rows if r['allotted']]:
        lab = campaign_label(head, shares.get(head, {}).get('level'))
        fell = {row: n for (h, row), n in from_head.items() if h == head and row != head and n}
        lost = quota[head] - sum(n for (h, _), n in from_head.items() if h == head)
        if fell:
            to = ', '.join(f"{n} to {campaign_label(row, shares.get(row, {}).get('level'))}"
                           for row, n in fell.items())
            gaps.append(f'{lab}: {sum(fell.values())} of {quota[head]} fell back ({to}); '
                        f"the head's share covers its whole chain")
        if lost > 0:
            gaps.append(f'{lab}: {lost} of {quota[head]} had no campaign that fits '
                        f'(fill:no_row_fits, no fallback row)')
    return rows, gaps


def read_shares(client, provider: str | None = None) -> dict:
    """The Campaigns tab's `Share %` per Live/Planning row, indexed by name,
    by campaign id and by sheet row (`row:<n>`, a pick's `campaign_row`; a
    what-if pick on a Planning row has only that). Headers are found by
    name; a missing name or Status raises `SheetError` and the caller carries
    on without shares. `Share %` is optional, as in C5: a tab from before it
    existed still lists its rows, each share reading None (`share n/a`)."""
    provider = (provider or os.environ.get('SENDING_PROVIDER') or 'smartlead').strip().lower()
    if provider not in EMAIL_ID_HEADERS:
        raise SheetError(f'SENDING_PROVIDER={provider!r} has no campaign-id column')
    rows = client.get(CAMPAIGNS_RANGE)
    header = [_norm_header(c) for c in (rows[0] if rows else [])]
    wanted = {'name': 'name', 'status': 'Status', 'share': 'Share %', 'level': 'target_level',
              'channel': 'channel', 'email_id': EMAIL_ID_HEADERS[provider],
              'linkedin_id': 'LinkedIn id'}
    col = {f: header.index(_norm_header(t)) for f, t in wanted.items() if _norm_header(t) in header}
    missing = [wanted[f] for f in ('name', 'status') if f not in col]
    if missing:
        raise SheetError(f'Campaigns tab header is missing: {missing}')
    out: dict = {}
    # Sheet row n is rows[n - 1]: the range starts at A1 with the header.
    for sheet_row, raw in enumerate(rows[1:], start=2):
        def cell(field: str) -> str:
            i = col.get(field)
            return str(raw[i] or '').strip() if i is not None and i < len(raw) else ''
        name = cell('name')
        status = parse_status(cell('status'))
        if not name or status == STATUS_ARCHIVED:
            continue
        share_text = cell('share').replace('%', '').strip()
        row = {'name': name, 'status': status,
               'share': round(float(share_text)) if share_text else None,
               'level': cell('level').upper(), 'channel': cell('channel') or 'Email',
               'email_id': cell('email_id'), 'linkedin_id': cell('linkedin_id')}
        out[name] = row
        out[f'row:{sheet_row}'] = row
        for cid in (row['email_id'], row['linkedin_id']):
            if cid:
                out[cid] = row
    return out


def _outcome_rows(doc) -> list[dict] | None:
    if not isinstance(doc, dict):
        return None
    report = doc.get('report') if isinstance(doc.get('report'), dict) else {}
    for cand in (doc.get('rows'), report.get('rows'), report.get('picks'), doc.get('picks')):
        if isinstance(cand, list) and any(isinstance(r, dict) and 'outcome' in r for r in cand):
            return [r for r in cand if isinstance(r, dict)]
    return None


def contact_outcomes(doc) -> Counter:
    """Outcome counts of one contact report. An outcome we do not know is
    counted under its own name, never dropped, so a new C4 code shows up."""
    return Counter(str(r.get('outcome') or 'no_outcome') for r in (_outcome_rows(doc) or []))


def pushed(dispatch_doc: dict) -> tuple[int, str]:
    """Applied: what the provider accepted. Dry: what passed the push
    stage, i.e. what would have been sent."""
    if dispatch_doc.get('applied'):
        return _int((dispatch_doc.get('report') or {}).get('pushed')), 'pushed'
    for stg in dispatch_doc.get('stages', []):
        if stg.get('name') == 'push':
            return _int(stg.get('passed')), 'would push'
    return 0, 'would push'


def held_by_reason(dispatch_docs: list[dict]) -> Counter:
    """Every dispatch stop by reason. `dispatch:not_in_batch` is left out:
    it is the queue's other batches, not anything held from this one."""
    return Counter(s.get('reason') for d in dispatch_docs for stg in d.get('stages', [])
                   for s in stg.get('stopped', [])
                   if s.get('reason') and s.get('reason') != 'dispatch:not_in_batch')


def spend_usd(doc) -> float:
    """A run's spend: the declared total, else the `*_usd` keys, else (a
    contact report) the per-row costs."""
    if not isinstance(doc, dict):
        return 0.0
    cost = doc.get('cost') if isinstance(doc.get('cost'), dict) else {}
    if _num(cost.get('total_usd')):
        return float(cost['total_usd'])
    parts = [v for k, v in cost.items() if k.endswith('_usd') and _num(v)]
    if parts:
        return float(sum(parts))
    total = 0.0
    for r in _outcome_rows(doc) or []:
        value = r.get('cost') if _num(r.get('cost')) else r.get('cost_usd')
        if _num(value):
            total += value
    return total


# ------------------------------------------------------------------- build

def _contact_sources(by_kind: dict[str, list]) -> tuple[list, list]:
    """One doc per contact step for outcomes (the `-contact` report first)
    and one for spend (the run report first), so a step that wrote both is
    never counted twice."""
    steps: dict[tuple, dict] = {}
    for kind in ('contact', 'contact_run'):
        for inp, doc in by_kind.get(kind, []):
            steps.setdefault((inp.batch, inp.step), {})[kind] = doc
    outcomes = [s.get('contact', s.get('contact_run')) for s in steps.values()]
    spend = [s.get('contact_run', s.get('contact')) for s in steps.values()]
    return outcomes, spend


def build_summary(date: str, label: str, inputs: list[Input], docs: dict, *,
                  shares: dict, shares_error: str | None, ledger_stage: dict,
                  kpi: dict | None = None, stop: str | None = None) -> dict:
    """Pure: the day's numbers from the parsed docs. `ledger_stage` is the
    `reports` stage dict, for the unbalanced/unreadable/unknown footer."""
    by_kind: dict[str, list] = {}
    for inp in inputs:
        if inp.ledger_id in docs:
            by_kind.setdefault(inp.kind, []).append((inp, docs[inp.ledger_id]))

    def of(kind):
        return [d for _, d in by_kind.get(kind, [])]

    searched, zero = accounts_searched([r for rows in of('accounts_csv') for r in rows])
    people = {inp.batch: d for inp, d in by_kind.get('people_csv', [])}
    banks = {inp.batch: d for inp, d in by_kind.get('bank', []) if isinstance(d, dict)}
    banked: Counter = Counter()
    for batch, rows in people.items():
        if batch in banks:
            banked.update(banked_by_persona(rows, banks[batch])[0])
    bank_applied = any(d.get('applied') for d in banks.values())

    picks_docs = [d for d in of('picks') if isinstance(d, dict)]
    picks_rows, still = picks_by_campaign(picks_docs, shares)
    needed_docs = [d for d in of('plan_artifact')
                   if isinstance(d, list) and d and isinstance(d[0], dict) and 'names' in d[0]]
    plan_people, plan_accounts, plan_rows = plan_table(picks_docs, shares)
    share_rows, share_gaps = share_check(_final_plans(by_kind.get('plan', [])), shares)
    outcome_docs, contact_spend = _contact_sources(by_kind)
    emails: Counter = Counter()
    for d in outcome_docs:
        emails.update(contact_outcomes(d))

    dispatches = [d for d in of('dispatch') if isinstance(d, dict)]
    push = [pushed(d) for d in dispatches]
    applied = any(d.get('applied') is True for d in dispatches)

    spend = {
        'find': sum(spend_usd(d) for d in of('find')),
        'contact': sum(spend_usd(d) for d in contact_spend),
        'openers': sum(spend_usd(d) for d in of('research')),
        'other': sum(spend_usd(d) for k in ('plan', 'plan_artifact', 'picks', 'bank', 'dispatch')
                     for d in of(k)),
    }
    spend = {k: round(v, 4) for k, v in spend.items()}
    spend['total'] = round(sum(spend.values()), 4)

    stopped = ledger_stage.get('stopped', [])
    return {
        'date': date, 'label': label, 'applied': applied,
        'batches': len({i.batch for i in inputs if i.batch is not None and i.ledger_id in docs}),
        'accounts_searched': searched, 'accounts_zero_found': zero,
        'people_found': sum(len(rows) for rows in people.values()),
        'banked_by_persona': dict(banked), 'banked_total': sum(banked.values()),
        'banked_label': 'banked' if bank_applied else 'would bank',
        'picks_total': sum(r['picks'] for r in picks_rows), 'still_need_email': still,
        'picks_by_channel': picks_by_channel(picks_docs),
        'picks_by_campaign': picks_rows,
        'emails': dict(emails),
        'pushed': sum(n for n, _ in push),
        'pushed_label': 'pushed' if any(lbl == 'pushed' for _, lbl in push) else 'would push',
        'held_by_reason': dict(held_by_reason(dispatches)),
        'spend_usd': spend, 'kpi': kpi, 'stop': stop,
        'unbalanced_reports': [f['detail'] for f in ledger_stage.get('flags', [])
                               if f['reason'] == 'summary:report_unbalanced'],
        'unreadable': [s['id'] for s in stopped if s['reason'] == 'summary:unreadable'],
        'unknown': [s['id'] for s in stopped if s['reason'] == 'summary:unknown_kind'],
        'shares_error': shares_error,
        'listing_groups': listing_groups(of('research'), needed_docs),
        'plan_people': plan_people, 'plan_accounts': plan_accounts, 'plan_rows': plan_rows,
        'share_rows': share_rows, 'share_gaps': share_gaps,
    }


# ------------------------------------------------------------------- render

def _persona_order(name: str) -> tuple:
    if name in PERSONA_ORDER:
        return (0, PERSONA_ORDER.index(name), name)
    return (2 if name == 'unlabelled' else 1, 0, name)


def render(s: dict) -> str:
    """Plain text, one line per fact, no emojis: Slack and a terminal show
    it the same."""
    lines = [f"Outbound loop {s['date']} ({s['label']}): "
             + ('LIVE' if s['applied'] else 'DRY RUN, nothing sent')]
    lines.append(f"Batches: {s['batches']}" + (f" · stopped: {s['stop']}" if s.get('stop') else ''))
    lines.append(f"Accounts searched: {s['accounts_searched']} ({s['accounts_zero_found']} found nobody)")
    personas = sorted(s['banked_by_persona'].items(), key=lambda kv: _persona_order(kv[0]))
    people = f"People: {s['people_found']} found, {s['banked_total']} {s['banked_label']}"
    if personas:
        people += ': ' + ' · '.join(f'{p} {n}' for p, n in personas)
    lines.append(people)
    lines.append(f"Picks: {s['picks_total']} ({s['still_need_email']} still need an email)")
    by_channel = s.get('picks_by_channel') or {}
    lines.append(f"Picks by channel: Email {by_channel.get('Email', 0)} · "
                 f"LinkedIn {by_channel.get('LinkedIn', 0)}")
    for r in s['picks_by_campaign']:
        if r['key'] == NO_CAMPAIGN:
            continue
        level = r['level'] or '?'
        of = f'LinkedIn {level}' if r.get('channel') == 'LinkedIn' else level
        share = f"share {r['share']}%" if r['share'] is not None else 'share n/a'
        held = ' (Planning, held)' if r['status'] == STATUS_PLANNING else ''
        lines.append(f"  {level} {r['name']}: {r['picks']} picks = {r['pct_of_level']}% of {of}"
                     f" · {share}{held}")
    no_campaign = sum(r['picks'] for r in s['picks_by_campaign'] if r['key'] == NO_CAMPAIGN)
    if no_campaign:
        lines.append(f'  no campaign: {no_campaign}')
    e = Counter(s['emails'])
    known = set(FOUND) | set(FAILED) | set(ERRORS)
    email = (f"Emails: {sum(e[k] for k in FOUND)} found ({e['found_verified']} verified, "
             f"{e['found_catch_all']} catch-all) · {sum(e[k] for k in FAILED)} failed "
             f"({e['not_found']} not found, {e['invalid']} invalid, {e['catch_all_cap']} catch-all cap)"
             f" · {sum(e[k] for k in ERRORS)} error")
    for name in sorted(k for k in e if k not in known):
        email += f' · {name} {e[name]}'
    lines.append(email)
    lines.append(f"{'Pushed' if s['pushed_label'] == 'pushed' else 'Would push'}: {s['pushed']}")
    held = sorted(s['held_by_reason'].items(), key=lambda kv: (-kv[1], kv[0]))
    lines.append('Held: ' + (' · '.join(f'{r} {n}' for r, n in held) if held else 'none'))
    sp = s['spend_usd']
    spend = (f"Spend: ${sp['total']:.2f} (find ${sp['find']:.2f} · contact ${sp['contact']:.2f}"
             f" · openers ${sp['openers']:.2f}")
    spend += f" · other ${sp['other']:.2f})" if sp['other'] else ')'
    lines.append(spend)
    if s.get('kpi'):
        em, li = s['kpi'].get('email') or {}, s['kpi'].get('linkedin') or {}
        lines.append(f"KPI: email E {em.get('E')} / P {em.get('P')} · "
                     f"LinkedIn E {li.get('E')} / P {li.get('P')}")
    bad, unread, unknown = s['unbalanced_reports'], s['unreadable'], s['unknown']
    if bad or unread or unknown:
        lines.append(f"Reports: {len(bad)} unbalanced: {', '.join(bad) or '-'}; "
                     f"{len(unread)} unreadable; {len(unknown)} unknown")
    lines += _tables(s)
    return '\n'.join(lines)


def _table(head: tuple[str, str], rows: list[tuple[str, int]]) -> list[str]:
    width = max([len(head[0])] + [len(r[0]) for r in rows])
    out = ['```', f'{head[0]:<{width}}  {head[1]}']
    out += [f'{label:<{width}}  {n:>{len(head[1])}}' for label, n in rows]
    return out + ['```']


def _tables(s: dict) -> list[str]:
    """The two tables every batch report ends with (Luka, 2026-10-06)."""
    out = ['', '*Listing groups*']
    out += _table(('Group', 'Accounts'), s.get('listing_groups') or [])
    out += ['', f"*Plan: {s.get('plan_people', 0)} people across {s.get('plan_accounts', 0)} accounts*"]
    if not s.get('share_rows'):
        return out + _table(('Campaign', 'People'), s.get('plan_rows') or [])
    rows = s['share_rows']
    width = max(len('Campaign'), *(len(r['label']) for r in rows))
    out += ['```', f"{'Campaign':<{width}}  Target  Allotted  Final  Final %"]
    level = None
    for r in rows:
        if level is not None and r['level'] != level:
            out.append('')
        level = r['level']
        target = f"{r['share']}%" if r['share'] is not None else '-'
        out.append(f"{r['label']:<{width}}  {target:>6}  {r['allotted']:>8}  {r['final']:>5}  "
                   f"{r['final_pct']:>6}%")
    out.append('```')
    out += [f'- {g}' for g in s.get('share_gaps') or []] or ['- every campaign matches its share']
    return out


# ------------------------------------------------------------------- run

def post(text: str, *, opener=None) -> dict:
    """One Slack attempt via `notify_slack`; token and channel from env."""
    return notify_slack(text, opener=opener)


# `run` takes a `post` flag, which shadows the function inside it.
_send = post


def run(date: str, label: str, *, post: bool = False, sheet=None, kpi: dict | None = None,
        stop: str | None = None, write_run_report: bool = True,
        opener=None) -> tuple[int, dict]:
    """The whole summary as one ledgered run. Slack is touched only when
    `post` is True. Returns (exit code, result) where result carries the
    summary, text, slack outcome, report path and any error line."""
    started = now_iso()
    ledger = Ledger('planner', vocabulary=REASONS, flag_vocabulary=FLAGS)
    inputs = load_inputs(date, label)
    docs = ledger_inputs(ledger, inputs)
    stage = next(s for s in ledger.to_dict() if s['name'] == 'reports')

    shares, shares_error = {}, None
    if sheet is not None:
        try:
            shares = read_shares(sheet)
        except (SheetError, ValueError, ArithmeticError, OSError, subprocess.SubprocessError) as e:
            # A sheet hiccup costs the Share % column, never the summary.
            shares_error = f'{type(e).__name__}: {e}'
    summary = build_summary(date, label, inputs, docs, shares=shares, shares_error=shares_error,
                            ledger_stage=stage, kpi=kpi, stop=stop)
    text = render(summary)
    error = None if inputs else f'no loop reports for {date} / {label}'

    slack = None
    if post and inputs:
        target = f'slack:{date}-loop-{label}'
        pst = ledger.stage('post', input='slack')
        pst.arrive(target)
        res = _send(text, opener=opener)
        slack = {'ok': bool(res.get('ok')), 'status': res.get('status'), 'error': res.get('error')}
        if slack['ok']:
            pst.pass_on(target)
        else:
            pst.stop(target, 'summary:post_failed', slack['error'] or 'unknown')

    path, written = None, None
    if write_run_report:
        path, written = write_report(
            tool='planner', label=f'loop-{label}-summary', ledger=ledger, started=started,
            ended=now_iso(), cost={}, applied=post,
            extra={'summary': summary, 'text': text, 'slack': slack})
        if path is None:
            error = error or f"report not written: {written.get('run_report_error')}"

    balanced = ledger.balanced()
    ok = (error is None and balanced and (not post or (slack is not None and slack['ok'])))
    result = {'summary': summary, 'text': text, 'slack': slack, 'path': path,
              'balanced': balanced, 'error': error, 'ledger': ledger.to_dict()}
    return (0 if ok else 1), result


def empty_day(date: str, *, write_run_report: bool = True) -> tuple[int, dict]:
    """`--date` alone on a day no loop ran: still a ledgered run (nothing
    arrived, so it balances) with its own report, and exit 0."""
    started = now_iso()
    ledger = Ledger('planner', vocabulary=REASONS, flag_vocabulary=FLAGS)
    ledger.stage('reports', input='run reports').arrive([])
    text = f'Outbound loop {date}: no loop ran (no loop reports on disk)'
    path = None
    if write_run_report:
        path, _ = write_report(tool='planner', label='loop-summary', ledger=ledger,
                               started=started, ended=now_iso(), cost={}, applied=False,
                               extra={'summary': None, 'text': text, 'slack': None})
    balanced = ledger.balanced()
    error = None if path or not write_run_report else 'report not written'
    return (0 if balanced and error is None else 1), {
        'summary': None, 'text': text, 'slack': None, 'path': path, 'balanced': balanced,
        'error': error, 'ledger': ledger.to_dict()}


def _print_result(result: dict) -> None:
    print(result['text'])
    if result['path']:
        print(f"summary report: {result['path']}")
    if result['error']:
        print(result['error'], file=sys.stderr)
    if not result['balanced']:
        print('summary ledger UNBALANCED', file=sys.stderr)
    if result['slack'] is not None:
        if result['slack']['ok']:
            print('slack: posted', file=sys.stderr)
        else:
            print(f"slack: NOT delivered ({result['slack']['error']})", file=sys.stderr)


def main(argv=None, *, opener=None) -> int:
    parser = argparse.ArgumentParser(prog='python3 -m tools.planner.summary',
                                     description="The day's loop summary; dry unless --post.")
    parser.add_argument('--date', required=True)
    parser.add_argument('--label', help='the loop run to summarise; omitted = every loop that day')
    parser.add_argument('--kpi', help='{"email":{"P":n,"E":n},"linkedin":{"P":n,"E":n}}')
    parser.add_argument('--stop')
    parser.add_argument('--post', action='store_true')
    parser.add_argument('--no-sheet', action='store_true')
    parser.add_argument('--fixtures')
    parser.add_argument('--no-report', action='store_true')
    args = parser.parse_args(argv)

    if args.post and not args.label:
        parser.error('--post needs --label: the one Slack message is for the run it names')
    kpi = None
    if args.kpi:
        try:
            kpi = json.loads(args.kpi)
        except ValueError as e:
            parser.error(f'--kpi is not JSON: {e}')
        if not isinstance(kpi, dict):
            parser.error('--kpi must be a JSON object')
    if args.no_sheet:
        sheet = None
    elif args.fixtures:
        sheet = FixtureSheet.from_dir(args.fixtures)
    else:
        sheet = GsheetsCLI()

    labels = [args.label] if args.label else day_labels(args.date)
    if not labels:
        code, result = empty_day(args.date, write_run_report=not args.no_report)
        _print_result(result)
        return code
    codes = []
    for i, label in enumerate(labels):
        if i:
            print()
        code, result = run(args.date, label, post=args.post, sheet=sheet, kpi=kpi,
                           stop=args.stop, write_run_report=not args.no_report, opener=opener)
        _print_result(result)
        codes.append(code)
    return max(codes)


if __name__ == '__main__':
    sys.exit(main())
