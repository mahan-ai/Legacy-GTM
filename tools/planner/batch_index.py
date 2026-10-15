"""
One clean summary row per outbound batch, read from the ~100 loose run files
a batch already left across `tools/finder/runs`, `tools/planner/runs`,
`tools/research/runs` and `tools/ingest/runs`.

WHY: Luka will have another agent analyse 10 outbound batches for
optimization opportunities. An analyst should not have to open every run
file by hand to see what one batch did — it should start from one row in
`context/history/batch-index.jsonl` per batch.

Pure reader, stdlib only, no network, never writes anything but the one
index file (and only with `--append`). Every field is `null` when its
source file does not exist yet (a batch mid-run, most of its steps not
reached) — a partial row is the normal case, never a crash.

    python3 -m tools.planner.batch_index --batch loop-oct07-b1 \\
        --plan-date 2026-10-06 --today 2026-10-07
    python3 -m tools.planner.batch_index --batch loop-oct07-b1 \\
        --plan-date 2026-10-06 --today 2026-10-07 --append
    python3 -m tools.planner.batch_index --selftest
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone

from . import facts
from .models import LISTING_CATEGORY

INDEX_PATH = 'context/history/batch-index.jsonl'


# ------------------------------------------------------------- file helpers

def _read_json(path: str):
    """The parsed doc, or `None`. Missing, unreadable and not-JSON are all
    the same answer to a reporting tool asking "does this step's file exist
    yet" — never a reason to crash."""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _glob(root: str, pattern: str) -> list[str]:
    return sorted(os.path.normpath(p) for p in glob.glob(os.path.join(root, pattern)))


def _num(value) -> float:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


def _stage(doc, name: str) -> dict | None:
    if not isinstance(doc, dict):
        return None
    for s in doc.get('stages') or []:
        if isinstance(s, dict) and s.get('name') == name:
            return s
    return None


def _minutes(started: str, ended: str) -> float | None:
    try:
        s = datetime.fromisoformat(started.replace('Z', '+00:00'))
        e = datetime.fromisoformat(ended.replace('Z', '+00:00'))
    except (AttributeError, ValueError):
        return None
    return round((e - s).total_seconds() / 60, 2)


def _span_minutes(docs: list) -> float | None:
    """Wall-clock minutes from the earliest `started` to the latest `ended`
    across a step's reports — never the SUM of each report's own duration,
    which overcounts the moment a step's files ran in parallel (the
    finder's per-domain find reports do exactly that). `None` when no
    report in the list carries both timestamps."""
    starts = [d['started'] for d in docs if isinstance(d, dict) and d.get('started')]
    ends = [d['ended'] for d in docs if isinstance(d, dict) and d.get('ended')]
    if not starts or not ends:
        return None
    return _minutes(min(starts), max(ends))


def _as_of_midnight(today: str) -> datetime:
    y, m, d = (int(x) for x in today.split('-'))
    return datetime(y, m, d, tzinfo=timezone.utc)


# -------------------------------------------------------------- per-source

# Any run date, not only `--today`: a batch's files carry the date each step
# ran, and both systems pass the plan day as `--today` (batch.py finish,
# batch-to-review-v5.js). cursor-oct14a started 23:00Z on 10-13 with plan
# day 10-14, so its finder files were dated 10-13 and all four index rows
# read `finder: null` ($9.59 missing). Labels are never reused (the finder
# refuses a used label), so `<date>-<batch>-` is one batch on any date.
ANY_DATE = '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'


def _find_docs(root, batch, today) -> list[tuple[str, dict]]:
    """`tools/finder/runs/<any date>-<batch>-find-*.json` — the per-account
    find reports. The sibling `-find-*-accounts.csv`/`-people.csv` files
    never match this glob (wrong extension), so they're never summed in;
    nor does a team-page `-site-email-facts.json`."""
    out = []
    for p in _glob(root, f'tools/finder/runs/{ANY_DATE}-{batch}-find-*.json'):
        if p.endswith('-site-email-facts.json'):
            continue
        d = _read_json(p)
        if d is not None:
            out.append((p, d))
    return out


def _finder_block(docs: list[tuple[str, dict]]) -> dict | None:
    if not docs:
        return None
    searched = sum(_num((d.get('cost') or {}).get('accounts_searched')) for _, d in docs)
    people = sum(_num((d.get('cost') or {}).get('people')) for _, d in docs)
    spend = sum(_num((d.get('cost') or {}).get('total_usd')) for _, d in docs)
    return {
        'searched_accounts': searched,
        'people_found': people,
        'people_per_searched_account': round(people / searched, 2) if searched else None,
        'spend_usd': round(spend, 4),
    }


def _bank_docs(root, batch) -> list[tuple[str, dict]]:
    out = []
    for p in _glob(root, f'tools/ingest/runs/*-{batch}-bank*.json'):
        d = _read_json(p)
        if d is not None:
            out.append((p, d))
    return out


def _preferred(docs: list[tuple[str, dict]]) -> tuple[str, dict] | tuple[None, None]:
    """The one doc to read a single value off, when a batch left both a dry
    and an applied report for the same step: the applied one wins (it's
    what actually happened), else the latest filename."""
    if not docs:
        return None, None
    applied = [pd for pd in docs if pd[1].get('applied') is True]
    return sorted(applied or docs, key=lambda pd: pd[0])[-1]


def _banked(docs: list[tuple[str, dict]]) -> int | None:
    _, d = _preferred(docs)
    if d is None:
        return None
    stage = _stage(d, 'write')
    return stage.get('passed') if stage else None


def _account_sizes(accounts) -> dict | None:
    if not isinstance(accounts, list):
        return None
    counts: Counter = Counter()
    for a in accounts:
        if isinstance(a, dict):
            counts[a.get('employee_range') or 'unknown'] += 1
    return dict(counts)


def _listing_groups(root, today, plan_doc) -> tuple[dict | None, list[str]]:
    """Accounts per `listing_category`, over the final plan's own accounts,
    read from the exact facts files the plan recorded in `facts_paths`
    (`facts.load`, the same R1 reader the planner itself uses — never a
    second implementation of "which file wins for this account"). `None`
    when the plan has no accounts, named no facts files, or a named file
    can't be read (`facts.load` raises `ValueError` on that; a plan would
    treat it as fatal, this reporting tool just can't answer yet)."""
    if not isinstance(plan_doc, dict):
        return None, []
    accounts = plan_doc.get('accounts')
    facts_paths = plan_doc.get('facts_paths')
    if not isinstance(accounts, list) or not accounts or not facts_paths:
        return None, []
    paths = [os.path.normpath(os.path.join(root, p)) for p in facts_paths]
    try:
        index = facts.load(paths, _as_of_midnight(today))
    except ValueError:
        return None, []
    counts: Counter = Counter()
    for a in accounts:
        account_id = a.get('record_id') if isinstance(a, dict) else None
        fact = index.account.get(account_id, {}).get(LISTING_CATEGORY) if account_id else None
        counts[fact.value if fact else 'not_researched'] += 1
    groups = {'with_days': counts.get('with_days', 0), 'no_days': counts.get('no_days', 0),
              'none': counts.get('none', 0), 'not_researched': counts.get('not_researched', 0)}
    groups.update({k: v for k, v in counts.items() if k not in groups})
    return groups, [p for p in paths if os.path.isfile(p)]


def _picks_block(plan_doc) -> dict | None:
    if not isinstance(plan_doc, dict) or not isinstance(plan_doc.get('picks'), list):
        return None
    picks = plan_doc['picks']
    by: dict = {}
    by_channel = {'Email': 0, 'LinkedIn': 0}   # 2026-10-08: email and LinkedIn in parallel
    with_email = 0
    for p in picks:
        if not isinstance(p, dict):
            continue
        if str(p.get('email') or '').strip():
            with_email += 1
        lane = p.get('lane') or 'unknown'
        level = p.get('level') or 'unknown'
        by.setdefault(lane, {})
        by[lane][level] = by[lane].get(level, 0) + 1
        channel = p.get('channel') or 'Email'
        by_channel[channel] = by_channel.get(channel, 0) + 1
    return {'total': len(picks), 'by': by, 'by_channel': by_channel, 'with_email': with_email}


def _share_check_block(plan_doc) -> dict | None:
    """Per row, from the plan's own `allocation.groups`/`allocation.walk` —
    target share, allotted (`quota`), final (`assigned`) — plus the walk's
    own counters verbatim. Records what the plan doc actually carries,
    nothing derived or invented."""
    if not isinstance(plan_doc, dict) or not isinstance(plan_doc.get('allocation'), dict):
        return None
    alloc = plan_doc['allocation']
    groups = []
    for g in alloc.get('groups') or []:
        rows = [{'row': r.get('name'), 'status': r.get('status'), 'share': r.get('share'),
                 'quota': r.get('quota'), 'assigned': r.get('assigned')}
                for r in (g.get('rows') or []) if isinstance(r, dict)]
        groups.append({'persona': g.get('persona'), 'size': g.get('size'), 'rows': rows})
    return {'groups': groups, 'walk': alloc.get('walk')}


def _contact_docs(root, batch) -> list[tuple[str, dict]]:
    out = []
    for p in _glob(root, f'tools/finder/runs/*-{batch}-c*-contact.json'):
        d = _read_json(p)
        if d is not None:
            out.append((p, d))
    return out


_FOUND = ('found_verified', 'found_catch_all')
_FAILED = ('not_found', 'invalid', 'catch_all_cap')


def _contact_block(docs: list[tuple[str, dict]]) -> dict | None:
    """People, not lookup rows (bug 34, 2026-10-09): a person tried in three
    rounds is one person, counted by their LAST round's outcome, so b1's 43
    "failed" rows read as the 17 people they were. `vendor_errors` (last
    outcome `api_error`: a vendor error or a budget stop, the lookup never
    answered) is its own count, never a failed lookup."""
    if not docs:
        return None
    last: dict = {}
    spend = 0.0
    for _, d in sorted(docs, key=lambda pd: (str(pd[1].get('started') or ''), pd[0])):
        for row in ((d.get('report') or {}).get('rows')) or []:
            # `contact:on_file` is no lookup (bug 4 sends fresh on-file
            # emails through contact only to be queued): never a find.
            if isinstance(row, dict) and row.get('record_id') and row.get('outcome') \
                    and row.get('reason') != 'contact:on_file':
                last[row['record_id']] = row['outcome']
        spend += _num((d.get('cost') or {}).get('total_usd'))
    outcomes = Counter(last.values())
    return {'rounds': len(docs),
            'emails_found': sum(outcomes[o] for o in _FOUND),
            'emails_failed': sum(outcomes[o] for o in _FAILED),
            'vendor_errors': outcomes['api_error'],
            'spend_usd': round(spend, 4)}


def _openers_docs(root, batch, today) -> tuple[list, list, list, list[str]]:
    """One glob over `<any date>-<batch>-openers*-openers-*.json` catches every
    round's ingest/prepare/stamp reports (`-openers-openers-ingest.json`,
    `-openers-b-openers-stamp.json`, ...); classified by their own suffix."""
    ingest, stamp, prepare, paths = [], [], [], []
    for p in _glob(root, f'tools/research/runs/{ANY_DATE}-{batch}-openers*-openers-*.json'):
        d = _read_json(p)
        if d is None:
            continue
        paths.append(p)
        if p.endswith('-ingest.json'):
            ingest.append(d)
        elif p.endswith('-stamp.json'):
            stamp.append(d)
        elif p.endswith('-prepare.json'):
            prepare.append(d)
    return ingest, stamp, prepare, paths


def _openers_block(ingest: list, stamp: list, prepare: list) -> dict | None:
    if not (ingest or stamp or prepare):
        return None
    prompts = sum(len(((d.get('report') or {}).get('prompts')) or []) for d in prepare)
    ingest_passed = sum(_num((_stage(d, 'openers') or {}).get('passed')) for d in ingest)
    ingest_stopped = sum(len((_stage(d, 'openers') or {}).get('stopped') or []) for d in ingest)
    stamp_passed = sum(_num((_stage(d, 'stamp') or {}).get('passed')) for d in stamp)
    stamp_stopped = sum(len((_stage(d, 'stamp') or {}).get('stopped') or []) for d in stamp)
    # The stamp is the final land (into Attio); fall back to ingest's own
    # passed count when no stamp report exists yet for this round.
    passed = stamp_passed if stamp else ingest_passed
    return {'prompts': prompts, 'passed': passed, 'stopped': ingest_stopped + stamp_stopped}


def _hooks_docs(root, batch, today) -> tuple[list, list[str]]:
    docs, paths = [], []
    pattern = os.path.join(root, f'tools/research/runs/{ANY_DATE}-{batch}-hooks*')
    for d in sorted(p for p in glob.glob(pattern) if os.path.isdir(p)):
        path = os.path.normpath(os.path.join(d, 'state.json'))
        doc = _read_json(path)
        if doc is not None:
            docs.append(doc)
            paths.append(path)
    return docs, paths


def _hooks_block(docs: list) -> dict | None:
    if not docs:
        return None
    status_counts: Counter = Counter()
    exa_usd = 0.0
    for d in docs:
        people = d.get('people') if isinstance(d, dict) else None
        if isinstance(people, dict):
            for person in people.values():
                if isinstance(person, dict):
                    status_counts[person.get('status') or 'unknown'] += 1
        exa_usd += _num((d.get('cost') or {}).get('exa_usd'))
    return {'people_by_status': dict(status_counts), 'exa_usd': round(exa_usd, 4)}


def _review_docs(root, batch) -> list[tuple[str, dict]]:
    out = []
    for p in _glob(root, f'tools/ingest/runs/*-{batch}-review*.json'):
        d = _read_json(p)
        if d is not None:
            out.append((p, d))
    return out


def _review_block(docs: list[tuple[str, dict]]) -> dict | None:
    """`rendered` is the review count: every email the last review run
    rendered is in Attio review. `changed_last_render` is only what that
    run changed (a re-render leaves the unchanged ones out), so b1 read 3
    in review instead of 21 when it was read as the count (bug 34)."""
    _, d = _preferred(docs)
    if d is None:
        return None
    rev = (d.get('report') or {}).get('review') or {}
    written = rev.get('written')
    if written is None:
        written = rev.get('would_write')
    return {'rendered': rev.get('rendered'), 'changed_last_render': written,
            'by_reason': rev.get('by_reason') or {}}


# ------------------------------------------------------------------- build

def build_row(batch: str, *, plan_date: str, today: str, root: str = '.') -> dict:
    """One batch's summary row, reading only files that already exist under
    `root` (default the cwd, i.e. the repo root in real use). Never raises
    on a missing file — a batch still mid-run is a valid, partial row."""
    run_files: list[str] = []

    plan_path = os.path.normpath(
        os.path.join(root, 'tools/planner/runs', f'{plan_date}-{batch}-final-plan.json'))
    plan_doc = _read_json(plan_path)
    if plan_doc is not None:
        run_files.append(plan_path)
    accounts = plan_doc.get('accounts') if isinstance(plan_doc, dict) else None

    find_docs = _find_docs(root, batch, today)
    run_files += [p for p, _ in find_docs]

    bank_docs = _bank_docs(root, batch)
    run_files += [p for p, _ in bank_docs]

    listing_groups, listing_paths = _listing_groups(root, today, plan_doc)
    run_files += listing_paths

    contact_docs = _contact_docs(root, batch)
    run_files += [p for p, _ in contact_docs]

    ingest, stamp, prepare, openers_paths = _openers_docs(root, batch, today)
    run_files += openers_paths

    hooks_docs, hooks_paths = _hooks_docs(root, batch, today)
    run_files += hooks_paths

    review_docs = _review_docs(root, batch)
    run_files += [p for p, _ in review_docs]

    # `<batch>-listings`, not `<batch>*listings`: b1 must not read b10's.
    listings_paths = _glob(root, f'tools/research/runs/{ANY_DATE}-{batch}-listings*.json')
    listings_docs = []
    for p in listings_paths:
        d = _read_json(p)
        if d is not None:
            listings_docs.append(d)
            run_files.append(p)

    finder_block = _finder_block(find_docs)
    contact_block = _contact_block(contact_docs)
    hooks_block = _hooks_block(hooks_docs)
    finder_spend = finder_block['spend_usd'] if finder_block else None
    contact_spend = contact_block['spend_usd'] if contact_block else None
    hooks_exa = hooks_block['exa_usd'] if hooks_block else None
    total_spend = round(sum(v or 0.0 for v in (finder_spend, contact_spend, hooks_exa)), 4)

    return {
        'batch': batch,
        'plan_date': plan_date,
        'run_date': today,
        'accounts': accounts,
        'account_sizes': _account_sizes(accounts),
        'finder': finder_block,
        'banked': _banked(bank_docs),
        'listing_groups': listing_groups,
        'picks': _picks_block(plan_doc),
        'share_check': _share_check_block(plan_doc),
        'contact': contact_block,
        'research': {
            'openers': _openers_block(ingest, stamp, prepare),
            'hooks': hooks_block,
        },
        'review': _review_block(review_docs),
        'spend_usd': {'finder': finder_spend, 'contact': contact_spend,
                      'hooks_exa': hooks_exa, 'total': total_spend},
        'minutes_by_step': {
            'find': _span_minutes([d for _, d in find_docs]),
            'bank': _span_minutes([d for _, d in bank_docs]),
            'listings': _span_minutes(listings_docs),
            'contact': _span_minutes([d for _, d in contact_docs]),
            'openers': _span_minutes(ingest + stamp + prepare),
            'hooks': _span_minutes(hooks_docs),
            'review': _span_minutes([d for _, d in review_docs]),
        },
        'run_files': sorted(set(run_files)),
    }


# ------------------------------------------------------------------ append

def append_row(row: dict, *, path: str = INDEX_PATH) -> tuple[bool, str | None]:
    """Appends one line, append-mode only. NEVER read-then-rewrite — that
    idiom (`open(p, 'w').write(open(p).read() + row)`) wiped
    `loop-ledger.md` once (`context/history`'s own gotcha). The existing
    file is only ever read to check for a duplicate batch label, never
    rewritten; refuses (no write at all) when that batch is already in
    it."""
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    existing = json.loads(line)
                except ValueError:
                    continue
                if isinstance(existing, dict) and existing.get('batch') == row.get('batch'):
                    return False, f"batch {row.get('batch')!r} is already indexed in {path}"
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(row))
        f.write('\n')
    return True, None


# ----------------------------------------------------------------- selftest

def _check(label: str, condition: bool, failures: list[str]) -> None:
    print(f"  {'PASS' if condition else 'FAIL'}  {label}")
    if not condition:
        failures.append(label)


def _write(path: str, doc: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f)


def selftest() -> list[str]:
    """Fixture files in a tempdir, no network, no real repo file touched.
    Covers a missing file (the whole batch is simply absent) and the
    append-dedupe. Returns the failing check labels."""
    import shutil
    import tempfile

    failures: list[str] = []
    root = tempfile.mkdtemp(prefix='batch-index-selftest-')
    try:
        batch, plan_date, today = 'fx-b1', '2026-01-01', '2026-01-02'

        _write(os.path.join(root, 'tools/planner/runs', f'{plan_date}-{batch}-final-plan.json'), {
            'accounts': [
                {'record_id': 'acc1', 'name': 'Acme PM', 'domain': 'acme.com', 'employee_range': '11-50'},
                {'record_id': 'acc2', 'name': 'Beta PM', 'domain': 'beta.com', 'employee_range': '51-250'},
            ],
            'facts_paths': [f'tools/research/runs/{today}-{batch}-facts.json'],
            'picks': [
                {'record_id': 'p1', 'account_id': 'acc1', 'lane': 'sales', 'level': 'L4',
                 'email': 'a@acme.com'},
                {'record_id': 'p2', 'account_id': 'acc2', 'lane': 'podcast', 'level': 'L3', 'email': ''},
            ],
            'allocation': {
                'groups': [{'persona': 'C-suite', 'size': 2, 'rows': [
                    {'name': 'sales/.../slow-listing', 'status': 'Live', 'share': 50.0,
                     'quota': 1, 'assigned': 1}]}],
                'walk': {'facts': True, 'fell_back': 0, 'no_row_fits': 0, 'facts_pending': 0,
                         'landed': [{'head': 'sales/.../slow-listing', 'row': 'sales/.../slow-listing',
                                     'status': 'Live', 'count': 1}]},
            },
        })
        _write(os.path.join(root, 'tools/research/runs', f'{today}-{batch}-facts.json'), {
            'run_id': 'fx', 'generated_at': f'{today}T00:00:00Z',
            'facts': [{'scope': 'account', 'account_id': 'acc1', 'domain': 'acme.com',
                       'found_at': today, 'expires_at': '2026-01-04',
                       'name': 'listing_category', 'value': 'with_days', 'source_url': '', 'evidence': ''}],
        })
        _write(os.path.join(root, 'tools/finder/runs', f'{today}-{batch}-find-acme-com.json'), {
            'tool': 'finder', 'run_id': 'fx', 'label': 'fx',
            'started': f'{today}T10:00:00Z', 'ended': f'{today}T10:01:00Z', 'applied': False,
            'stages': [], 'cost': {'total_usd': 0.1, 'accounts_searched': 1, 'people': 5},
            'timings': {}, 'balanced': True, 'unbalanced': [], 'report': {},
        })
        _write(os.path.join(root, 'tools/ingest/runs', f'{today}-{batch}-bank.json'), {
            'tool': 'ingest', 'run_id': 'fx', 'label': 'fx',
            'started': f'{today}T11:00:00Z', 'ended': f'{today}T11:05:00Z', 'applied': True,
            'stages': [{'name': 'write', 'arrived': 5, 'passed': 4, 'stopped': [], 'flags': [],
                        'seconds': 0.1}],
            'cost': {}, 'timings': {}, 'balanced': True, 'unbalanced': [], 'report': {},
        })
        _write(os.path.join(root, 'tools/finder/runs', f'{today}-{batch}-c1-contact.json'), {
            'tool': 'finder', 'run_id': 'fx', 'label': 'fx',
            'started': f'{today}T12:00:00Z', 'ended': f'{today}T12:02:00Z', 'applied': True,
            'stages': [], 'cost': {'total_usd': 0.05}, 'timings': {}, 'balanced': True,
            'unbalanced': [],
            'report': {'outcome_counts': {'found_verified': 2, 'found_catch_all': 0, 'not_found': 1,
                                           'invalid': 0, 'catch_all_cap': 0, 'api_error': 1},
                       'rows': [{'record_id': 'p1', 'outcome': 'found_verified'},
                                {'record_id': 'p2', 'outcome': 'found_verified'},
                                {'record_id': 'p3', 'outcome': 'api_error'},
                                {'record_id': 'p4', 'outcome': 'not_found'}]},
        })
        # Round 2 re-tries p3 (vendor error in round 1) and p4: each is one
        # person, counted by their last outcome (bug 34).
        _write(os.path.join(root, 'tools/finder/runs', f'{today}-{batch}-c2-contact.json'), {
            'tool': 'finder', 'run_id': 'fx', 'label': 'fx',
            'started': f'{today}T12:01:00Z', 'ended': f'{today}T12:02:00Z', 'applied': True,
            'stages': [], 'cost': {'total_usd': 0.0}, 'timings': {}, 'balanced': True,
            'unbalanced': [],
            'report': {'outcome_counts': {'found_verified': 0, 'found_catch_all': 0, 'not_found': 2,
                                           'invalid': 0, 'catch_all_cap': 0, 'api_error': 1},
                       'rows': [{'record_id': 'p3', 'outcome': 'not_found'},
                                {'record_id': 'p4', 'outcome': 'not_found'},
                                {'record_id': 'p5', 'outcome': 'api_error'},
                                {'record_id': 'p6', 'outcome': 'found_verified',
                                 'reason': 'contact:on_file'}]},
        })
        _write(os.path.join(root, 'tools/research/runs', f'{today}-{batch}-openers-openers-prepare.json'), {
            'started': f'{today}T13:00:00Z', 'ended': f'{today}T13:00:01Z', 'stages': [],
            'cost': {}, 'report': {'prompts': ['p1.md', 'p2.md']},
        })
        _write(os.path.join(root, 'tools/research/runs', f'{today}-{batch}-openers-openers-ingest.json'), {
            'started': f'{today}T13:01:00Z', 'ended': f'{today}T13:01:01Z',
            'stages': [{'name': 'openers', 'arrived': 2, 'passed': 2, 'stopped': [], 'flags': [],
                        'seconds': 0.0}],
            'cost': {}, 'report': {},
        })
        _write(os.path.join(root, 'tools/research/runs', f'{today}-{batch}-openers-openers-stamp.json'), {
            'started': f'{today}T13:02:00Z', 'ended': f'{today}T13:02:05Z',
            'stages': [{'name': 'stamp', 'arrived': 2, 'passed': 2, 'stopped': [], 'flags': [],
                        'seconds': 0.0}],
            'cost': {}, 'report': {},
        })
        _write(os.path.join(root, 'tools/research/runs', f'{today}-{batch}-hooks', 'state.json'), {
            'run_id': 'fx', 'label': 'fx', 'started': f'{today}T14:00:00Z', 'source': 'x',
            'people': {'pid1': {'status': 'tiered'}, 'pid2': {'status': 'done'}},
            'batches': {}, 'dig_list': [],
            'cost': {'exa_searches': 2, 'exa_usd': 0.03, 'exa_usd_by_person': {}, 'exa_adapted': False,
                     'exa_usd_avg_per_person': 0.015},
            'write_no_angle': [],
        })
        _write(os.path.join(root, 'tools/ingest/runs', f'{today}-{batch}-review.json'), {
            'tool': 'ingest', 'run_id': 'fx', 'label': 'fx',
            'started': f'{today}T15:00:00Z', 'ended': f'{today}T15:00:30Z', 'applied': True,
            'stages': [], 'cost': {},
            'report': {'review': {'picks': 2, 'rendered': 2, 'written': 1, 'unchanged': 1,
                                   'approval_kept': 0, 'reset_to_draft': 0, 'by_reason': {}}},
        })

        row = build_row(batch, plan_date=plan_date, today=today, root=root)

        print('a populated batch')
        _check('batch/plan_date/run_date carried through',
               (row['batch'], row['plan_date'], row['run_date']) == (batch, plan_date, today), failures)
        _check('accounts come from the frozen final plan', len(row['accounts'] or []) == 2, failures)
        _check('account_sizes counts by employee_range',
               row['account_sizes'] == {'11-50': 1, '51-250': 1}, failures)
        _check('finder: searched/found/per-account/spend',
               row['finder'] == {'searched_accounts': 1, 'people_found': 5,
                                  'people_per_searched_account': 5.0, 'spend_usd': 0.1}, failures)
        _check('banked: rows passing the bank report\'s write stage', row['banked'] == 4, failures)
        _check('listing_groups: with_days/no_days/none/not_researched over the plan\'s accounts',
               row['listing_groups'] == {'with_days': 1, 'no_days': 0, 'none': 0, 'not_researched': 1},
               failures)
        _check('picks: total, with_email, by lane/level, by channel',
               row['picks'] == {'total': 2, 'with_email': 1,
                                 'by': {'sales': {'L4': 1}, 'podcast': {'L3': 1}},
                                 'by_channel': {'Email': 2, 'LinkedIn': 0}}, failures)
        _check('share_check: per-row share/quota/assigned from allocation.groups',
               row['share_check']['groups'][0]['rows'][0]
               == {'row': 'sales/.../slow-listing', 'status': 'Live', 'share': 50.0, 'quota': 1,
                   'assigned': 1}, failures)
        _check('share_check: walk recorded verbatim', row['share_check']['walk']['landed'][0]['count'] == 1,
               failures)
        _check('contact: unique people by last outcome, vendor errors apart (bug 34)',
               row['contact'] == {'rounds': 2, 'emails_found': 2, 'emails_failed': 2,
                                  'vendor_errors': 1, 'spend_usd': 0.05},
               failures)
        _check('research.openers: prompts/passed/stopped from ingest+stamp',
               row['research']['openers'] == {'prompts': 2, 'passed': 2, 'stopped': 0}, failures)
        _check('research.hooks: people by final status + exa cost',
               row['research']['hooks'] == {'people_by_status': {'tiered': 1, 'done': 1}, 'exa_usd': 0.03},
               failures)
        _check('review: rendered is the count in review, apart from the last render\'s changes (bug 34)',
               row['review'] == {'rendered': 2, 'changed_last_render': 1, 'by_reason': {}}, failures)
        _check('spend_usd rolls up finder + contact + hooks_exa',
               row['spend_usd'] == {'finder': 0.1, 'contact': 0.05, 'hooks_exa': 0.03, 'total': 0.18},
               failures)
        _check('minutes_by_step: find/bank/contact/openers/review spans',
               (row['minutes_by_step']['find'], row['minutes_by_step']['bank'],
                row['minutes_by_step']['contact'], row['minutes_by_step']['openers'],
                row['minutes_by_step']['review'])
               == (1.0, 5.0, 2.0, 2.08, 0.5), failures)
        _check('minutes_by_step: null where a report has none (listings, hooks)',
               row['minutes_by_step']['listings'] is None and row['minutes_by_step']['hooks'] is None,
               failures)
        _check('run_files lists what it actually read', len(row['run_files']) >= 8, failures)

        print('a batch with no files at all')
        empty = build_row('nope-batch', plan_date=plan_date, today=today, root=root)
        _check('every section is null, never a crash',
               empty['accounts'] is None and empty['finder'] is None and empty['banked'] is None
               and empty['listing_groups'] is None and empty['picks'] is None
               and empty['share_check'] is None and empty['contact'] is None
               and empty['research']['openers'] is None and empty['research']['hooks'] is None
               and empty['review'] is None, failures)
        _check('spend_usd still rolls up to 0 with every component null',
               empty['spend_usd'] == {'finder': None, 'contact': None, 'hooks_exa': None, 'total': 0.0},
               failures)
        _check('run_files is empty', empty['run_files'] == [], failures)

        print('a round that crosses UTC midnight (cursor-oct14a, 10-13 23:00Z, plan day 10-14)')
        mid, run_day, plan_day = 'mid-b1', '2026-01-02', '2026-01-03'
        _write(os.path.join(root, 'tools/finder/runs', f'{run_day}-{mid}-find-acme-com.json'), {
            'started': f'{run_day}T23:10:00Z', 'ended': f'{run_day}T23:12:00Z',
            'cost': {'total_usd': 0.4, 'accounts_searched': 1, 'people': 7}})
        _write(os.path.join(root, 'tools/finder/runs', f'{plan_day}-{mid}-find-beta-com.json'), {
            'started': f'{plan_day}T00:10:00Z', 'ended': f'{plan_day}T00:11:00Z',
            'cost': {'total_usd': 0.2, 'accounts_searched': 1, 'people': 3}})
        _write(os.path.join(root, 'tools/finder/runs', f'{run_day}-{mid}-find-acme-com-site-email-facts.json'),
               {'cost': {'total_usd': 9.0}})
        _write(os.path.join(root, 'tools/research/runs', f'{run_day}-{mid}-openers-openers-prepare.json'), {
            'started': f'{run_day}T23:30:00Z', 'ended': f'{run_day}T23:30:01Z', 'report': {'prompts': ['p.md']}})
        _write(os.path.join(root, 'tools/research/runs', f'{run_day}-{mid}-hooks', 'state.json'), {
            'people': {'x': {'status': 'stamped'}}, 'cost': {'exa_usd': 0.05}})
        _write(os.path.join(root, 'tools/research/runs', f'{run_day}-{mid}-listings-listings-ingest.json'), {
            'started': f'{run_day}T23:20:00Z', 'ended': f'{run_day}T23:25:00Z'})
        _write(os.path.join(root, 'tools/research/runs', f'{run_day}-mid-b10-listings-listings-ingest.json'), {
            'started': f'{run_day}T01:00:00Z', 'ended': f'{run_day}T09:00:00Z'})
        row_mid = build_row(mid, plan_date=plan_date, today=plan_day, root=root)
        _check('finder spend from both run dates (10-13 and 10-14 files), never null',
               row_mid['finder'] == {'searched_accounts': 2, 'people_found': 10, 'people_per_searched_account': 5.0,
                                     'spend_usd': 0.6}, failures)
        _check('a site-email-facts file is no find report', row_mid['spend_usd']['finder'] == 0.6, failures)
        _check('openers and hooks from the day before the plan day',
               row_mid['research']['openers'] == {'prompts': 1, 'passed': 0, 'stopped': 0}
               and row_mid['research']['hooks'] == {'people_by_status': {'stamped': 1}, 'exa_usd': 0.05}, failures)
        _check('listings from the day before, never b10\'s', row_mid['minutes_by_step']['listings'] == 5.0, failures)

        print('append + dedupe')
        index_path = os.path.join(root, 'context/history/batch-index.jsonl')
        ok1, why1 = append_row(row, path=index_path)
        ok2, why2 = append_row(row, path=index_path)
        with open(index_path, encoding='utf-8') as f:
            lines = [ln for ln in f.read().splitlines() if ln.strip()]
        _check('first append succeeds', ok1 is True and why1 is None, failures)
        _check('a second append for the same batch is refused, not written',
               ok2 is False and why2 is not None, failures)
        _check('the file still holds exactly one line (append-only, never rewritten)',
               len(lines) == 1, failures)
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print(f'\n{len(failures)} failing check(s)' if failures else '\nall batch_index checks passed')
    return failures


# ----------------------------------------------------------------------- cli

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python3 -m tools.planner.batch_index',
                                     description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--batch', help='batch label, e.g. loop-oct07-b1')
    parser.add_argument('--plan-date', help='the date the batch was planned, YYYY-MM-DD')
    parser.add_argument('--today', help="the batch's own run date, YYYY-MM-DD")
    parser.add_argument('--append', action='store_true',
                        help=f'also append the row to {INDEX_PATH}')
    parser.add_argument('--selftest', action='store_true', help='fixtures only, no network')
    args = parser.parse_args(argv)

    if args.selftest:
        return 0 if not selftest() else 1

    if not (args.batch and args.plan_date and args.today):
        parser.error('--batch, --plan-date and --today are all required')

    row = build_row(args.batch, plan_date=args.plan_date, today=args.today)
    print(json.dumps(row, indent=2))

    if args.append:
        ok, why = append_row(row)
        if not ok:
            print(f'not appended: {why}', file=sys.stderr)
            return 1
        print(f'appended to {INDEX_PATH}', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
