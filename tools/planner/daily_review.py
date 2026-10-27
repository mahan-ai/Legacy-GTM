"""
The daily outbound review (Luka, 2026-10-07/08): one command that says
whether the paid vendors are working, how far the north star is, and what
the batches since the last review produced.

    python3 -m tools.planner.daily_review                 # today, dry: prints only
    python3 -m tools.planner.daily_review --date 2026-10-09
    python3 -m tools.planner.daily_review --write         # + dated block in outbound-kpis.md
    python3 -m tools.planner.daily_review --slack         # + short post to #alerts

WHY vendor health comes first: two paid email vendors failed silently for
three weeks (Anymailfinder's parser, Prospeo's lapsed plan) and nobody
noticed. Every paid vendor gets a line over the last 24 hours and 7 days,
and a red flag leads the review when one is taking calls and finding
nothing, refusing, erroring, running low, or renewing within 10 days.

North star: 100 conversations by 2026-12-31. A conversation is an in-ICP
person replying with interest, any campaign: an Attio enrollment with
interest_status Interested / Meeting booked or outcome Replied - positive /
Meeting booked, or a person with that contact_status (the fast-reply
categories land there through the Smartlead category webhook).

Read-only toward every vendor and Attio. The only writes are the run report
(`tools/planner/runs/<date>-daily-review.json`, every run) and, with
`--write`, one dated block in `context/history/outbound-kpis.md` (newest
first). Definitions are the KPI file's own; what the review watches besides
the run reports (floors, renewals, open tests, baseline) is
`context/history/review-watchlist.json`.

Costs are vendor costs only: no Claude tokens, no fixed stack (Luka,
2026-10-08).

The month tabs' E cells are SUMIFS formulas over the planner sheet's Batches
tab since 2026-10-15, so a red flag also leads when batch_log.verify finds
E or the tab disagreeing with Attio for today or yesterday (read-only).
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

KPI_PATH = 'context/history/outbound-kpis.md'
WATCHLIST_PATH = 'context/history/review-watchlist.json'
RUNS_DIR = 'tools/planner/runs'
REPORT_LABEL = 'daily-review'

EMAIL_FINDERS = ('findymail', 'prospeo', 'anymailfinder', 'icypeas', 'enrow')
VENDORS = EMAIL_FINDERS + ('vulnv', 'apify', 'exa', 'openrouter')
LABEL = {'findymail': 'Findymail', 'prospeo': 'Prospeo', 'anymailfinder': 'Anymailfinder',
         'icypeas': 'Icypeas', 'enrow': 'Enrow', 'vulnv': 'vulnv (Apify verifier)',
         'apify': 'Apify (LinkedIn pulls)', 'exa': 'Exa', 'openrouter': 'OpenRouter',
         'inboxkit': 'InboxKit'}
# Vendors whose job is to find something, so "calls > 0 and finds = 0" is a defect.
FINDING_VENDORS = EMAIL_FINDERS + ('vulnv', 'apify')
VULNV_ACTOR = 'vulnv~email-validator'
APIFY_FAILED = frozenset({'FAILED', 'TIMED-OUT', 'ABORTED'})
WINDOWS = (('24h', timedelta(hours=24)), ('7d', timedelta(days=7)))

SEQUENCED_STOPS = frozenset({'fill:in_sequence', 'fill:replied', 'fill:contacted_recently'})
BAD_STATUSES = frozenset({'Unreachable', 'Borderline'})          # plus every 'Out - ...'
POSITIVE_INTEREST = ('Interested', 'Meeting booked')
POSITIVE_OUTCOME = ('Replied - positive', 'Meeting booked')
FOUND_OUTCOMES = ('found_verified', 'found_catch_all')
RAN_OUTCOMES = FOUND_OUTCOMES + ('not_found', 'invalid', 'catch_all_cap')
# A lookup the budget stopped or a recent check skipped never ran.
NOT_RUN_REASONS = frozenset({'contact:budget_exceeded', 'contact:checked_recently', 'contact:on_file'})
FINDER_ORDER_DEFAULT = ('findymail', 'prospeo', 'anymailfinder')
LEVELS = ('L4', 'L3', 'L2', 'L1')
RENEWAL_DAYS = 10


# =================================================================== helpers

def _read_json(path: str):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _num(v) -> float:
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def parse_ts(value) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        ts = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def review_clock(day: date, now: datetime) -> datetime:
    """The review's 'now': the real clock for today, the end of the day for
    a past `--date` (so a re-run of yesterday reads yesterday's windows)."""
    if day >= now.date():
        return now
    return datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=timezone.utc)


def is_bad(icp_status) -> bool:
    """The KPI file's 'bad': Out, Unreachable or Borderline. Blank is eligible."""
    s = (icp_status or '').strip()
    return s.startswith('Out') or s in BAD_STATUSES


def size_band(employee_range) -> str:
    return {'11-50': '11–50', '51-250': '51–250'}.get(employee_range or '', employee_range or 'unknown')


def _r(x, n=2):
    return None if x is None else round(x, n)


def _fmt(x, n=2, dash='–') -> str:
    if x is None:
        return dash
    return f'{x:.{n}f}' if isinstance(x, float) else str(x)


def _pct(x) -> str:
    return '–' if x is None else f'{x * 100:.0f}%'


def load_env(root: str) -> dict:
    """`.env` as a dict (never exported, never printed), the process env
    winning on a clash."""
    env: dict = {}
    try:
        with open(os.path.join(root, '.env'), encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                env[k.replace('export ', '').strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    env.update({k: v for k, v in os.environ.items() if v})
    return env


# ============================================================ run reports

def load_reports(root: str, since: datetime, until: datetime) -> dict:
    """The run reports that called a paid vendor, `started` inside the
    window: contact runs (email finders + vulnv), find runs (Apify, Exa,
    OpenRouter) and hooks research state (Exa). A filename's date prefix
    pre-filters so a 1,600-file directory is not parsed every day."""
    floor = (since - timedelta(days=1)).date().isoformat()

    def recent(paths):
        for p in paths:
            name = os.path.basename(os.path.dirname(p) if p.endswith('state.json') else p)
            if name[:10] >= floor:
                yield p

    def inside(doc):
        ts = parse_ts(doc.get('started')) if isinstance(doc, dict) else None
        return ts is not None and since <= ts <= until

    out: dict = {'contact': [], 'find': [], 'hooks': []}
    for p in recent(sorted(glob.glob(os.path.join(root, 'tools/finder/runs/*.json')))):
        d = _read_json(p)
        if not inside(d):
            continue
        cost = d.get('cost') if isinstance(d.get('cost'), dict) else {}
        if p.endswith('-contact.json'):
            out['contact'].append(d)
        elif 'apify_usd' in cost or 'exa_usd' in cost:
            out['find'].append(d)
    for p in recent(sorted(glob.glob(os.path.join(root, 'tools/research/runs/*hooks*/state.json')))):
        d = _read_json(p)
        if inside(d):
            out['hooks'].append(d)
    return out


def _rows(doc) -> list[dict]:
    rows = ((doc or {}).get('report') or {}).get('rows') if isinstance(doc, dict) else None
    return [r for r in rows or [] if isinstance(r, dict)]


def _stage(doc, name) -> dict:
    for s in (doc or {}).get('stages') or []:
        if isinstance(s, dict) and s.get('name') == name:
            return s
    return {}


def has_vendor_telemetry(doc) -> bool:
    """Contact reports since 1600692 carry `vendor_calls` per row; older
    ones only say which vendor found an email."""
    return any(r.get('vendor_calls') for r in _rows(doc)) or bool(
        ((doc or {}).get('report') or {}).get('vendor_http_status'))


def _blank_usage() -> dict:
    # finds counts every find; tracked_finds only those from reports with
    # per-vendor telemetry, the only ones comparable with calls.
    return {'calls': 0, 'finds': 0, 'tracked_finds': 0, 'refusals': 0, 'errors': 0, 'statuses': {},
            'usd': 0.0, 'calls_known': True, 'calls_partial': False}


def vendor_usage(reports: dict, *, since: datetime, apify_runs: list | None = None,
                 vulnv_actor_id: str | None = None) -> dict:
    """{vendor: {calls, finds, refusals, errors, statuses, usd, calls_known}}
    for every report/run started at or after `since`. Pure.

    Email finders: calls/refusals/errors from per-row `vendor_calls` (a pick
    the adapter never sent is not a call); finds from them too, else from
    the row's `email_source` on a report with no telemetry; $ from
    `cost.by_kind['<vendor>_find']`. vulnv and Apify: runs, failed runs and
    $ from the live Apify run list when given, else the reports' own
    numbers; vulnv finds = addresses the verify stage passed, Apify finds =
    people the find runs found, and `paid_find_runs` = the find runs whose
    `apify_usd` > 0, the calls the zero-finds alarm weighs those finds
    against (same reports, see red_flags). Exa: searches and $ from hooks
    state plus find runs' `exa_usd`. OpenRouter: the find runs' `llm_usd`."""
    use = {v: _blank_usage() for v in VENDORS}
    use['apify']['paid_find_runs'] = 0
    untracked = 0

    def at(doc):
        ts = parse_ts(doc.get('started'))
        return ts is not None and ts >= since

    for doc in [d for d in reports.get('contact', []) if at(d)]:
        cost = doc.get('cost') if isinstance(doc.get('cost'), dict) else {}
        kinds = cost.get('by_kind') if isinstance(cost.get('by_kind'), dict) else {}
        for v in EMAIL_FINDERS:
            use[v]['usd'] += _num(kinds.get(f'{v}_find'))
        tracked = has_vendor_telemetry(doc)
        if not tracked:
            untracked += 1
        for row in _rows(doc):
            if tracked:
                for call in row.get('vendor_calls') or []:
                    v = call.get('vendor')
                    if v not in use or call.get('http_status') is None:
                        continue
                    u = use[v]
                    u['calls'] += 1
                    verdict = call.get('verdict')
                    if verdict == 'found':
                        u['finds'] += 1
                        u['tracked_finds'] += 1
                    elif verdict in ('refused', 'error'):
                        u['refusals' if verdict == 'refused' else 'errors'] += 1
                        key = f"{call.get('http_status')} {verdict}"
                        u['statuses'][key] = u['statuses'].get(key, 0) + 1
            elif row.get('email_source') in EMAIL_FINDERS:
                use[row['email_source']]['finds'] += 1
        if not tracked:
            for v in EMAIL_FINDERS:
                if _num(kinds.get(f'{v}_find')) or any(r.get('email_source') == v for r in _rows(doc)):
                    use[v]['calls_partial'] = True
        verify, recheck = _stage(doc, 'verify'), _stage(doc, 'recheck')
        use['vulnv']['calls'] += _num(verify.get('arrived')) + _num(recheck.get('arrived'))
        use['vulnv']['finds'] += _num(verify.get('passed')) + _num(recheck.get('passed'))
        if apify_runs is None:
            use['vulnv']['usd'] += _num(kinds.get('verify')) + _num(kinds.get('catch_all_probe'))

    for doc in [d for d in reports.get('find', []) if at(d)]:
        cost = doc.get('cost') or {}
        use['apify']['finds'] += _num(cost.get('people'))
        use['apify']['paid_find_runs'] += int(_num(cost.get('apify_usd')) > 0)
        use['exa']['usd'] += _num(cost.get('exa_usd'))
        use['openrouter']['usd'] += _num(cost.get('llm_usd'))
        if apify_runs is None:
            use['apify']['usd'] += _num(cost.get('apify_usd'))
            use['apify']['calls_known'] = False
    for doc in [d for d in reports.get('hooks', []) if at(d)]:
        cost = doc.get('cost') or {}
        use['exa']['calls'] += _num(cost.get('exa_searches'))
        use['exa']['usd'] += _num(cost.get('exa_usd'))

    if apify_runs is not None:
        for run in apify_runs:
            ts = parse_ts(run.get('startedAt'))
            if ts is None or ts < since:
                continue
            vulnv = bool(vulnv_actor_id) and run.get('actId') == vulnv_actor_id
            u = use['vulnv' if vulnv else 'apify']
            if not vulnv:            # vulnv calls are addresses (verify stage), not runs
                u['calls'] += 1
            u['usd'] += _num(run.get('usageTotalUsd'))
            if run.get('status') in APIFY_FAILED:
                u['errors'] += 1
                u['statuses'][run['status']] = u['statuses'].get(run['status'], 0) + 1
    use['openrouter']['calls_known'] = False
    for v, u in use.items():
        u['usd'] = round(u['usd'], 4)
        if v not in EMAIL_FINDERS:
            u['tracked_finds'] = u['finds']
    use['_untracked_contact_reports'] = untracked
    return use


# ================================================================ balances

def _http(method: str, url: str, headers: dict, body=None, timeout: int = 20):
    """(status, parsed body or None, error text or None). Never raises."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        **headers, 'Content-Type': 'application/json', 'User-Agent': 'gtm-hub-daily-review'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, text = r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        status, text = e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:  # noqa: BLE001 — a network failure is an answer here
        return None, None, f'{type(e).__name__}: {str(e)[:120]}'
    try:
        return status, json.loads(text), None
    except ValueError:
        return status, None, text[:120]


INBOXKIT_WORKSPACE = 'da5d0fb6-a59d-433a-915f-28a44e56f5b6'   # tools/ingest/fleet_order.DEFAULT_WORKSPACE

# vendor: (env key, method, url, headers(key), body). Every one a free GET-style read.
BALANCE_READS = {
    'findymail': ('FINDYMAIL_API_KEY', 'GET', 'https://app.findymail.com/api/credits',
                  lambda k: {'Authorization': f'Bearer {k}'}, None),
    'prospeo': ('PROSPEO_API_KEY', 'POST', 'https://api.prospeo.io/account-information',
                lambda k: {'X-KEY': k}, {}),
    'anymailfinder': ('ANYMAILFINDER_API_KEY', 'GET', 'https://api.anymailfinder.com/v5.1/account',
                      lambda k: {'Authorization': k}, None),
    'enrow': ('ENROW_API_KEY', 'GET', 'https://api.enrow.io/account/info',
              lambda k: {'x-api-key': k}, None),
    'apify': ('APIFY_TOKEN', 'GET', 'https://api.apify.com/v2/users/me/limits',
              lambda k: {'Authorization': f'Bearer {k}'}, None),
    'openrouter': ('OPENROUTER_API_KEY', 'GET', 'https://openrouter.ai/api/v1/credits',
                   lambda k: {'Authorization': f'Bearer {k}'}, None),
    'inboxkit': ('INBOXKIT_API_KEY', 'GET', 'https://api.inboxkit.com/v1/api/billing/wallet',
                 lambda k: {'Authorization': f'Bearer {k}', 'X-Workspace-Id': INBOXKIT_WORKSPACE}, None),
}
NO_BALANCE_READ = {'icypeas': 'no free balance read wired', 'exa': 'no balance API'}


def parse_balance(vendor: str, status, body, error=None) -> dict:
    """One vendor's balance answer, normalised. Pure. `ok` False means the
    read itself failed (a revoked key is exactly the silent failure the
    review exists to catch)."""
    out = {'ok': False, 'value': None, 'unit': 'credits', 'detail': '', 'plan': None, 'renewal': None,
           'status': status}
    if status != 200 or not isinstance(body, dict):
        msg = ''
        if isinstance(body, dict):
            msg = str(body.get('message') or body.get('error') or body.get('error_code') or '')[:80]
        out['detail'] = f'HTTP {status}' + (f': {msg}' if msg else '') if status else (error or 'no answer')
        return out
    try:
        if vendor == 'findymail':
            out['value'] = float(body['credits'])
        elif vendor == 'prospeo':
            if body.get('error'):
                raise KeyError(body.get('error_code') or 'error')
            resp = body['response']
            out['value'] = float(resp['remaining_credits'])
            out['plan'] = resp.get('current_plan')
            out['renewal'] = (resp.get('next_quota_renewal_date') or '')[:10] or None
        elif vendor == 'anymailfinder':
            out['value'] = float(body['credits_left'])
        elif vendor == 'enrow':
            out['value'] = float(body['credits'])
        elif vendor == 'apify':
            d = body['data']
            out['unit'] = 'usd'
            out['value'] = round(float(d['limits']['maxMonthlyUsageUsd']) - float(d['current']['monthlyUsageUsd']), 2)
            out['detail'] = (f"${d['current']['monthlyUsageUsd']:.2f} of ${d['limits']['maxMonthlyUsageUsd']:g} "
                             f"monthly cap used")
        elif vendor == 'openrouter':
            d = body['data']
            out['unit'] = 'usd'
            out['value'] = round(float(d['total_credits']) - float(d['total_usage']), 2)
        elif vendor == 'inboxkit':
            out['value'] = float(body['credits_remaining'])
            out['detail'] = 'auto top-up ' + ('on' if body.get('auto_topup_enabled') else 'off')
        else:
            out['detail'] = 'unknown vendor'
            return out
    except (KeyError, TypeError, ValueError) as e:
        out['detail'] = f'unexpected answer ({type(e).__name__}: {str(e)[:60]})'
        return out
    out['ok'] = True
    return out


def read_balances(env: dict, http=_http) -> dict:
    out = {}
    for vendor, (key_name, method, url, headers, body) in BALANCE_READS.items():
        key = env.get(key_name)
        if not key:
            out[vendor] = {'ok': False, 'value': None, 'unit': 'credits', 'detail': f'{key_name} not set',
                           'plan': None, 'renewal': None, 'status': None}
            continue
        status, parsed, error = http(method, url, headers(key), body)
        out[vendor] = parse_balance(vendor, status, parsed, error)
    return out


def read_apify_runs(env: dict, since: datetime, http=_http) -> tuple[list | None, str | None, str | None]:
    """(runs started since `since`, the vulnv actor id, error). Pages the
    account's run list newest first until it passes `since`."""
    token = env.get('APIFY_TOKEN')
    if not token:
        return None, None, 'APIFY_TOKEN not set'
    headers = {'Authorization': f'Bearer {token}'}
    status, body, error = http('GET', f'https://api.apify.com/v2/acts/{VULNV_ACTOR}', headers)
    actor_id = ((body or {}).get('data') or {}).get('id') if status == 200 else None
    runs: list = []
    offset = 0
    while True:
        status, body, error = http('GET', f'https://api.apify.com/v2/actor-runs?desc=1&limit=1000&offset={offset}',
                                   headers)
        if status != 200 or not isinstance(body, dict):
            return None, actor_id, f'actor-runs HTTP {status} {error or ""}'.strip()
        items = (body.get('data') or {}).get('items') or []
        runs += items
        oldest = parse_ts(items[-1].get('startedAt')) if items else None
        if len(items) < 1000 or oldest is None or oldest < since:
            return runs, actor_id, None
        offset += 1000


def read_openrouter_usage(env: dict, http=_http) -> tuple[dict | None, str | None]:
    """This key's spend today and this week (UTC), from GET /api/v1/key."""
    key = env.get('OPENROUTER_API_KEY')
    if not key:
        return None, 'OPENROUTER_API_KEY not set'
    status, body, error = http('GET', 'https://openrouter.ai/api/v1/key', {'Authorization': f'Bearer {key}'})
    d = (body or {}).get('data') if isinstance(body, dict) else None
    if status != 200 or not isinstance(d, dict):
        return None, f'HTTP {status} {error or ""}'.strip()
    return {'day': _num(d.get('usage_daily')), 'week': _num(d.get('usage_weekly'))}, None


# =============================================================== red flags

def red_flags(usage: dict, balances: dict, watchlist: dict, today: date) -> list[str]:
    """The lines that lead the review. Pure. One per problem, in this order:
    a vendor taking calls and finding nothing, refusals, errors, a balance
    read that failed, a balance under its floor or a bad plan, a renewal
    within 10 days."""
    flags: list[str] = []
    for vendor in VENDORS:
        done = False
        for window, _ in WINDOWS:
            u = (usage.get(window) or {}).get(vendor)
            if not u or done:
                continue
            # Any find in the window (telemetry or not) means the vendor works:
            # a re-run of its own misses can rightly find nothing.
            # Calls and finds must come from the same evidence. Apify's run
            # list is account-wide (every machine), its finds only the finder
            # reports in this checkout: on 10-16 a laptop not yet pulled saw
            # 102 runs and 0 finds. So Apify weighs the finder runs that paid
            # it against those same runs' people, run list or not.
            if vendor == 'apify':
                calls, unit = u.get('paid_find_runs', 0), 'paid finder runs'
            else:
                calls, unit = (u['calls'] if u['calls_known'] else 0), 'calls'
            if vendor in FINDING_VENDORS and calls > 0 and u['finds'] == 0:
                flags.append(f"{LABEL[vendor]}: {calls} {unit} and 0 finds in the last {window}")
                done = True
            if u['refusals']:
                flags.append(f"{LABEL[vendor]}: {u['refusals']} refusals in the last {window} "
                             f"({_statuses(u['statuses'], 'refused')})")
                done = True
            if u['errors']:
                flags.append(f"{LABEL[vendor]}: {u['errors']} errors in the last {window} "
                             f"({_statuses(u['statuses'], None)})")
                done = True
    floors = watchlist.get('balance_floors') or {}
    bad_plans = watchlist.get('bad_plans') or {}
    for vendor, b in balances.items():
        if not b['ok']:
            flags.append(f"{LABEL.get(vendor, vendor)}: balance read failed ({b['detail']})")
            continue
        floor = floors.get(vendor, floors.get(f"{vendor}_{b['unit']}"))
        if floor is not None and b['value'] is not None and b['value'] < floor:
            flags.append(f"{LABEL.get(vendor, vendor)}: balance {_money(b)} is under the {floor:g} floor"
                         + (f" ({b['detail']})" if b.get('detail') else ''))
        if b.get('plan') and b['plan'] in (bad_plans.get(vendor) or []):
            flags.append(f"{LABEL.get(vendor, vendor)}: on the {b['plan']} plan")
    renewals = list(watchlist.get('renewals') or [])
    for vendor, b in balances.items():
        if b.get('ok') and b.get('renewal'):
            renewals.append({'vendor': vendor, 'date': b['renewal'], 'what': f"{b.get('plan') or ''} plan renews".strip()})
    for r in renewals:
        try:
            when = date.fromisoformat(r['date'])
        except (KeyError, TypeError, ValueError):
            continue
        days = (when - today).days
        if 0 <= days <= RENEWAL_DAYS:
            flags.append(f"{LABEL.get(r['vendor'], r['vendor'])}: renewal {r['date']} in {days} days"
                         + (f" ({r['what']})" if r.get('what') else ''))
        elif days < 0 and days >= -3:
            flags.append(f"{LABEL.get(r['vendor'], r['vendor'])}: renewal date {r['date']} has passed; "
                         f"update the watchlist once it is paid")
    return flags


def apify_unreported_note(usage: dict) -> str | None:
    """What the 10-16 false alarm really was, as a note, never a flag: the
    run list shows Apify runs in a window that has no paid finder report
    in this checkout, so its finds read 0 here (not pulled yet, or runs
    that are no finder run, e.g. presence). Pure."""
    for window, _ in WINDOWS:
        u = (usage.get(window) or {}).get('apify') or {}
        if u.get('calls_known') and u.get('calls', 0) > 0 and not u.get('paid_find_runs'):
            return (f"Apify: {u['calls']} runs in the last {window} and no finder report for them in this "
                    f"checkout, so finds read 0 here (git pull, then re-run; presence runs write none)")
    return None


BATCH_LOG_PATH = 'context/process/workflows/batch/batch_log.py'


def _mismatch_text(m: dict) -> str:
    if m.get('kind') == 'month_e':
        return f"{m.get('day')} {m.get('lane')} E {m.get('sheet')} (want {m.get('expected')})"
    if m.get('kind') == 'tab':
        return f"{m.get('day')} {m.get('lane')} tab {m.get('tab')} vs Attio {m.get('truth')}"
    if m.get('kind') == 'unread':
        return f"{m.get('what')} not read: {str(m.get('reason') or '')[:80]}"
    if m.get('kind') == 'adjust_missing':
        return f"{m.get('day')} adjustment {m.get('lane')} missing from the Batches tab"
    return ', '.join(f'{k} {v}' for k, v in m.items())[:120]


def batches_tab_flags(root: str, today: date, verify=None) -> tuple[list[str], str | None]:
    """(red flags, error) from batch_log.verify over yesterday and today.
    Read-only; any failure (no batch_log.py, no sheet helper, Attio down) is
    'batches tab not verified', never a crash."""
    days = [today - timedelta(days=1), today]
    try:
        if verify is None:
            import importlib.util
            path = os.path.join(root, BATCH_LOG_PATH)
            if not os.path.exists(path):
                return [], 'batches tab not verified (no batch_log.py)'
            spec = importlib.util.spec_from_file_location('batch_log', path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            verify = lambda ds: mod.verify(ds, root=os.path.abspath(root))  # noqa: E731
        mism = list(verify(days) or [])
    except Exception as e:  # noqa: BLE001
        return [], f'batches tab not verified ({type(e).__name__}: {str(e)[:150]})'
    if not mism:
        return [], None
    shown = '; '.join(_mismatch_text(m) for m in mism[:3]) + (f'; +{len(mism) - 3} more' if len(mism) > 3 else '')
    return [f"Batches tab: {len(mism)} mismatch(es) vs Attio on {days[0]}/{days[1]} ({shown}); "
            f"run python3 {BATCH_LOG_PATH} verify"], None


def _statuses(statuses: dict, verdict: str | None) -> str:
    items = [(k, n) for k, n in statuses.items()
             if verdict is None and not k.endswith(' refused') or verdict and k.endswith(f' {verdict}')]
    return ', '.join(f'{k} ×{n}' for k, n in sorted(items)) or 'no status'


def _money(b: dict) -> str:
    if b.get('value') is None:
        return '–'
    return f"${b['value']:.2f}" if b['unit'] == 'usd' else f"{b['value']:,.0f} credits"


# ============================================================== north star

def north_star(conversations: list[dict], enrolled: list[dict], today: date, ns: dict) -> dict:
    """Pure. `conversations`: [{person_id, date (YYYY-MM-DD or None), icp}];
    `enrolled`: [{person_id, date, outcome}]. Counts distinct people from
    `count_from` on; the pace line runs straight from `set_on` (0) to the
    deadline (target)."""
    target = int(ns.get('target', 100))
    deadline = date.fromisoformat(ns.get('deadline', '2026-12-31'))
    set_on = date.fromisoformat(ns.get('set_on', '2026-10-07'))
    count_from = ns.get('count_from', '2026-09-01')
    first: dict[str, str] = {}
    unclassified = set()
    for c in conversations:
        d = c.get('date')
        if not d or d < count_from or d > today.isoformat() or is_bad(c.get('icp')):
            continue
        pid = c['person_id']
        if pid not in first or d < first[pid]:
            first[pid] = d
        if not (c.get('icp') or '').strip():
            unclassified.add(pid)
    to_date = len(first)
    week_ago = (today - timedelta(days=7)).isoformat()
    new_7d = sum(1 for d in first.values() if d > week_ago)
    span = max((deadline - set_on).days, 1)
    line = round(target * min(max((today - set_on).days, 0), span) / span, 1)
    days_left = max((deadline - today).days, 1)
    remaining = max(target - to_date, 0)

    seq_people = {e['person_id'] for e in enrolled
                  if e.get('date') and count_from <= e['date'] <= today.isoformat()
                  and e.get('outcome') != 'Never sent'}
    seq_7d = {e['person_id'] for e in enrolled
              if e.get('date') and week_ago < e['date'] <= today.isoformat() and e.get('outcome') != 'Never sent'}
    rate = to_date / len(seq_people) if seq_people else None
    return {
        'target': target, 'deadline': deadline.isoformat(), 'to_date': to_date,
        'unclassified': len(unclassified), 'new_7d': new_7d,
        'pace_line': line, 'gap_to_line': round(to_date - line, 1),
        'days_left': days_left, 'needed_per_day': round(remaining / days_left, 2),
        'needed_per_week': round(remaining * 7 / days_left, 1),
        'sequenced_since': count_from, 'sequenced_people': len(seq_people),
        'conversation_rate': _r(rate, 4),
        'sequenced_per_day_7d': round(len(seq_7d) / 7, 1),
        'needed_sequenced_per_day': round(remaining / rate / days_left, 1) if rate else None,
    }


# ============================================================ batch KPIs

def account_buckets(ids: list[str], stats: dict) -> dict:
    """selected / missing / bad / empty / good, the KPI file's definitions.
    `missing` = selected but no Attio record any more (never good)."""
    selected = list(ids)
    missing = [i for i in selected if i not in stats]
    bad = [i for i in selected if i in stats and is_bad(stats[i].get('icp'))]
    empty = [i for i in selected if i in stats and not is_bad(stats[i].get('icp'))
             and not stats[i].get('people')]
    good = [i for i in selected if i in stats and not is_bad(stats[i].get('icp')) and stats[i].get('people')]
    return {'selected': len(selected), 'missing': len(missing), 'bad': len(bad), 'empty': len(empty),
            'good': len(good), 'good_unique': len(set(good)), 'good_ids': list(dict.fromkeys(good))}


def per_good(good_ids: list[str], stats: dict, find_rate: float | None) -> dict:
    """Per good account: found (target-role people), email-contactable
    (sequenced + ready on the bench + not-yet-looked-up × find rate),
    sequenced (split by the enrollment's channel). Pure."""
    n = len(good_ids)
    c: Counter = Counter()
    for i in good_ids:
        for p in stats[i]['people']:
            c['found'] += 1
            c[f"found_{p.get('level')}"] += 1
            state = p.get('state')
            c[state] += 1
            if state == 'sequenced':
                c['seq_linkedin' if p.get('channel') == 'LinkedIn' else 'seq_email'] += 1
            if state == 'no_email' and p.get('linkedin'):
                c['no_email_linkedin'] += 1
    expected = c['not_looked_up'] * find_rate if find_rate is not None else None
    contactable = c['sequenced'] + c['ready'] + (expected or 0)

    def avg(x):
        return round(x / n, 2) if n else None
    return {
        'accounts': n, 'found': avg(c['found']),
        'found_by_level': {lv: avg(c[f'found_{lv}']) for lv in LEVELS},
        'contactable': avg(contactable) if find_rate is not None else None,
        'ready': avg(c['ready']), 'expected': avg(expected) if expected is not None else None,
        'sequenced': avg(c['sequenced']), 'seq_email': avg(c['seq_email']),
        'seq_linkedin': avg(c['seq_linkedin']), 'no_email_linkedin': avg(c['no_email_linkedin']),
        'sequenced_total': c['sequenced'],
    }


def by_size(good_ids: list[str], stats: dict, find_rate) -> dict:
    groups: dict = defaultdict(list)
    for i in good_ids:
        groups[size_band(stats[i].get('size'))].append(i)
    return {band: per_good(ids, stats, find_rate) for band, ids in sorted(groups.items())}


def rung_rates(contact_docs: list[dict], order=FINDER_ORDER_DEFAULT) -> dict:
    """Email find rate by vendor rung over the batches' contact reports.
    Lookups that ran = rows that reached an outcome (never a budget stop,
    a re-check of an address on file or a recent check). The convention
    rung goes first; each vendor's rate is its finds over the lookups that
    reached it: its own calls when the report has per-vendor telemetry,
    else what the previous rung left (a miss falls through). Pure."""
    lookups = found = 0
    finds: Counter = Counter()
    reached_tel: Counter = Counter()
    untracked_lookups: Counter = Counter()      # per vendor: lookups from reports without telemetry
    extra = []
    for doc in contact_docs:
        tracked = has_vendor_telemetry(doc)
        for r in _rows(doc):
            if (r.get('outcome') not in RAN_OUTCOMES or r.get('email_source') == 'on_file'
                    or r.get('reason') in NOT_RUN_REASONS):
                continue
            lookups += 1
            if r.get('outcome') in FOUND_OUTCOMES:
                found += 1
            src = r.get('email_source')
            if src:
                finds[src] += 1
                if src not in order and src != 'convention' and src not in extra:
                    extra.append(src)
            if tracked:
                for call in r.get('vendor_calls') or []:
                    if call.get('http_status') is not None:
                        reached_tel[call.get('vendor')] += 1
                    if call.get('vendor') not in order and call.get('vendor') not in extra:
                        extra.append(call.get('vendor'))
            else:
                untracked_lookups['_rows'] += 1
    rungs = [{'rung': 'convention', 'reached': lookups, 'finds': finds['convention'],
              'rate': _r(finds['convention'] / lookups, 3) if lookups else None, 'measured': True}]
    left = lookups - finds['convention']
    tracked_share = (lookups - untracked_lookups['_rows'])
    for v in list(order) + extra:
        if tracked_share and not untracked_lookups['_rows']:
            reached, measured = reached_tel[v], True
        else:
            reached, measured = max(left, 0), not untracked_lookups['_rows']
        rungs.append({'rung': v, 'reached': reached, 'finds': finds[v],
                      'rate': _r(finds[v] / reached, 3) if reached else None, 'measured': measured})
        left -= finds[v]
    return {'lookups': lookups, 'found': found, 'rate': _r(found / lookups, 3) if lookups else None,
            'rungs': rungs}


def bottleneck(current: dict, baseline: dict) -> dict:
    """The stage furthest below the 2026-10-08 baseline, as a relative gap.
    Cost per sequenced lead counts the other way (higher is worse). Pure."""
    stages = [('good accounts share', 'good_share', True), ('found per good account', 'found_per_good', True),
              ('email find rate', 'email_find_rate', True),
              ('email-contactable per good account', 'contactable_per_good', True),
              ('sequenced per good account', 'sequenced_per_good', True),
              ('variable cost per sequenced lead', 'cost_per_sequenced_usd', False)]
    gaps = []
    for label, key, higher_better in stages:
        cur, base = current.get(key), baseline.get(key)
        if cur is None or not base:
            continue
        gap = (cur / base - 1) if higher_better else (base / cur - 1 if cur else 0)
        gaps.append((round(gap, 3), label, cur, base))
    if not gaps:
        return {'stage': None, 'line': 'Bottleneck: not computable (no stage has both a value and a baseline)'}
    gap, label, cur, base = min(gaps)
    if gap >= 0:
        return {'stage': None, 'gaps': gaps,
                'line': 'Bottleneck: no stage is below the 2026-10-08 baseline'}
    return {'stage': label, 'gap': gap, 'current': cur, 'baseline': base, 'gaps': gaps,
            'line': f'Bottleneck: {label} at {_fmt_stage(cur)} vs baseline {_fmt_stage(base)} '
                    f'({gap * 100:+.0f}%)'}


def _fmt_stage(x) -> str:
    return f'{x:.2f}' if isinstance(x, float) else str(x)


def open_tests_lines(tests: list[dict], today: date) -> list[str]:
    out = []
    for t in tests or []:
        if not t.get('started'):
            out.append(f"{t.get('name')}: not started" + (f" ({t['note']})" if t.get('note') else ''))
            continue
        readout = t.get('readout')
        when = ''
        if readout:
            days = (date.fromisoformat(readout) - today).days
            when = (f'readout {readout} (in {days} days)' if days > 0 else
                    f'readout {readout} (TODAY)' if days == 0 else f'readout {readout} (OVERDUE by {-days} days)')
        out.append(f"{t.get('name')}: started {t['started']}, {when or 'no readout date'}"
                   + (f"; metric: {t['metric']}" if t.get('metric') else ''))
    return out


# ============================================================== batches

def discover_batches(root: str) -> list[dict]:
    """Every loop batch with an applied dispatch: label, plan date, the 25
    selected account ids (`cohort_ids` of the final plan), the dispatch date
    and the people it pushed. A batch that only dry-ran is not sequenced."""
    out = []
    for path in sorted(glob.glob(os.path.join(root, RUNS_DIR, '*-final-plan.json'))):
        name = os.path.basename(path)
        plan_date, label = name[:10], name[11:-len('-final-plan.json')]
        dispatches = []
        for pattern in (f'*-{label}-dispatch*.json', f'*-{label}-redispatch*.json'):
            for p in glob.glob(os.path.join(root, 'tools/ingest/runs', pattern)):
                d = _read_json(p)
                if isinstance(d, dict) and d.get('applied') is True:
                    dispatches.append(d)
        if not dispatches:
            continue
        plan = _read_json(path) or {}
        ids = plan.get('cohort_ids') or [a.get('record_id') for a in plan.get('accounts') or []
                                         if isinstance(a, dict)]
        finds = glob.glob(os.path.join(root, 'tools/finder/runs', f'*-{label}-find-*.json'))
        run_dates = Counter(os.path.basename(p)[:10] for p in finds)
        out.append({
            'label': label, 'plan_date': plan_date,
            'run_date': run_dates.most_common(1)[0][0] if run_dates else plan_date,
            'dispatched_on': min((d.get('started') or '')[:10] for d in dispatches),
            'pushed': sum(_num((d.get('report') or {}).get('pushed')) for d in dispatches),
            'selected_ids': [i for i in ids if i], 'loop': True,
        })
    # b2 before b10
    return sorted(out, key=lambda b: [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', b['label'])])


def legacy_batches(root: str, watchlist: dict) -> list[dict]:
    """The batches before the loop (T1–T3), from the watchlist's cohort files."""
    out = []
    for b in watchlist.get('batches_before_loop') or []:
        ids: list[str] = []
        try:
            if b.get('cohort_txt'):
                with open(os.path.join(root, b['cohort_txt']), encoding='utf-8') as f:
                    ids = [ln.split()[0] for ln in f if ln.strip()]
            elif b.get('accounts_csv'):
                with open(os.path.join(root, b['accounts_csv']), encoding='utf-8') as f:
                    ids = [r['record_id'] for r in csv.DictReader(f) if r.get('record_id')]
        except OSError:
            ids = []
        out.append({'label': b['label'], 'selected_ids': ids, 'loop': False, 'dispatched_on': None,
                    'pushed': None})
    return out


def batch_contact_docs(root: str, label: str) -> list[dict]:
    docs = []
    for p in sorted(glob.glob(os.path.join(root, 'tools/finder/runs', f'*-{label}-c*-contact.json'))):
        d = _read_json(p)
        if isinstance(d, dict):
            docs.append(d)
    return docs


def last_review(root: str, before: str) -> dict | None:
    """The newest earlier review that wrote its KPI block."""
    best = None
    for p in glob.glob(os.path.join(root, RUNS_DIR, f'*-{REPORT_LABEL}*.json')):
        d = _read_json(p)
        if not isinstance(d, dict) or not d.get('kpi_written') or (d.get('review_date') or '') > before:
            continue
        if best is None or (d.get('ended') or '') > (best.get('ended') or ''):
            best = d
    return best


def batch_section(batches: list[dict], stats: dict, contact_docs: list[dict], spend_usd: float | None,
                  find_rate: float | None) -> dict:
    """KPIs over a set of batches. Pure."""
    ids = [i for b in batches for i in b['selected_ids']]
    acc = account_buckets(ids, stats)
    pg = per_good(acc['good_ids'], stats, find_rate)
    rr = rung_rates(contact_docs)
    seq_total = pg['sequenced_total']
    n_batches = len(batches)
    return {
        'batches': [b['label'] for b in batches], 'accounts': {k: v for k, v in acc.items() if k != 'good_ids'},
        'per_good': pg, 'by_size': by_size(acc['good_ids'], stats, find_rate),
        'sequenced_per_batch': round(seq_total / n_batches, 1) if n_batches else None,
        'sequenced_per_selected': round(seq_total / acc['selected'], 2) if acc['selected'] else None,
        'rungs': rr, 'spend_usd': _r(spend_usd, 4),
        'cost_per_sequenced_usd': (round(spend_usd / seq_total, 3) if spend_usd is not None and seq_total
                                   else None),
        'good_share': round(acc['good'] / acc['selected'], 3) if acc['selected'] else None,
    }


def stage_values(section: dict) -> dict:
    pg = section['per_good']
    return {'good_share': section.get('good_share'), 'found_per_good': pg.get('found'),
            'email_find_rate': section['rungs'].get('rate'), 'contactable_per_good': pg.get('contactable'),
            'sequenced_per_good': pg.get('sequenced'), 'cost_per_sequenced_usd': section.get('cost_per_sequenced_usd')}


# ============================================================ batch tables

def plan_tables(plans: list[dict], listing: list[dict]) -> list[str]:
    """The two tables every batch report ends with (batch-report-tables),
    from the final plans' own allocation and the batch index's listing
    groups, so no sheet read is needed: Campaigns-tab order is the row
    number the plan recorded."""
    from .summary import LISTING_GROUPS, NOT_RESEARCHED, _tables, share_check
    counts: Counter = Counter()
    for g in listing:
        counts.update({k: v for k, v in (g or {}).items() if isinstance(v, int)})
    listing_rows = [(label, counts.get(key, 0)) for key, label in LISTING_GROUPS]
    if counts.get('not_researched'):
        listing_rows.append((NOT_RESEARCHED, counts['not_researched']))
    shares: dict = {}
    channel_of: dict = {}
    picks = [p for plan in plans for p in plan.get('picks') or [] if isinstance(p, dict)]
    for p in picks:
        if p.get('campaign_row') is not None:
            channel_of[p['campaign_row']] = p.get('channel') or 'Email'
    for plan in plans:
        for g in (plan.get('allocation') or {}).get('groups') or []:
            for r in g.get('rows') or []:
                if r.get('row') is None or f"row:{r['row']}" in shares:
                    continue
                m = re.search(r'/(L[1-4])/', r.get('name') or '')
                row = {'name': r['name'], 'level': m.group(1) if m else None, 'share': r.get('share'),
                       'channel': channel_of.get(r['row'], 'Email')}
                shares[f"row:{r['row']}"] = row
                shares.setdefault(r['name'], row)
    share_rows, gaps = share_check([{'report': {'allocation': p.get('allocation')}} for p in plans], shares)
    # Across several batches the per-level rounding lines are noise; the
    # fallbacks and the people no row fit are the gaps worth reading.
    rounding = [g for g in gaps if ', rounded to ' in g]
    gaps = [g for g in gaps if ', rounded to ' not in g]
    if rounding:
        gaps.append(f'{len(rounding)} small-level rounding gaps (each batch report lists them)')
    s = {'listing_groups': listing_rows, 'plan_people': len(picks),
         'plan_accounts': len({p.get('account_id') for p in picks if p.get('account_id')}),
         'share_rows': share_rows, 'share_gaps': gaps, 'plan_rows': []}
    return _tables(s)


# ============================================================ Attio reads

def _ref(record: dict, slug: str) -> str | None:
    v = (record.get('values') or {}).get(slug) or []
    return v[0].get('target_record_id') if v and isinstance(v[0], dict) else None


def attio_account_stats(attio, ids: list[str], today: date) -> dict:
    """{account_id: {icp, size, people: [{level, state, channel, linkedin}]}}
    for target-role people only, screened exactly as the planner screens
    them (`fill.screen_person`), as the 2026-10-08 baseline did."""
    from tools.ingest import account_state
    from tools.ingest.attio import Attio
    from . import accounts as A, fill
    from .models import SENDABLE_VERIFICATION

    companies, people_by, enr_by = A.load_cohort(attio, list(dict.fromkeys(ids)))
    persona_fn, _ = fill.load_persona_fn()
    stats: dict = {}
    for co in companies:
        cid = Attio.record_id(co)
        enrollments = enr_by.get(cid, [])
        view = account_state.account_view(co, people_by.get(cid, []), enrollments, today=today)
        active = set(view.active_person_ids)
        channel_by_person: dict = {}
        for e in sorted(enrollments, key=lambda e: Attio.value(e, 'enrolled_date') or ''):
            if Attio.value(e, 'outcome') != 'Never sent':
                channel_by_person[_ref(e, 'person')] = Attio.value(e, 'channel') or 'Email'
        people = []
        for p in people_by.get(cid, []):
            s = fill.screen_person(p, enrollments, active, today=today, persona_fn=persona_fn)
            if not s.persona:
                continue
            rid = Attio.record_id(p)
            if s.stop == 'fill:person_suppressed':
                state = 'dead'
            elif s.stop in SEQUENCED_STOPS:
                state = 'sequenced'
            elif (p.get('values') or {}).get('email_addresses') and \
                    Attio.value(p, 'email_verification') in SENDABLE_VERIFICATION:
                state = 'ready'
            elif Attio.value(p, 'contact_checked_at'):
                state = 'no_email'
            else:
                state = 'not_looked_up'
            people.append({'level': s.level, 'state': state, 'channel': channel_by_person.get(rid),
                           'linkedin': bool(Attio.value(p, 'linkedin'))})
        stats[cid] = {'icp': Attio.value(co, 'icp_status'), 'size': Attio.value(co, 'employee_range'),
                      'people': people}
    return stats


# Sales hook x magnet canaries (CONTEXT.md §3.14, F22.11): "canaries never
# inflate the north star." The one canary company's name, never imported
# from `tools.ingest.canary` (W5, not merged on this branch yet) — the same
# "copy, never import" pattern `models.MAGNET_USE_CASE` uses.
CANARY_COMPANY_NAME = 'Nairon E2E Canary'


def attio_conversations(attio) -> list[dict]:
    """Every person with a positive enrollment or a positive contact_status,
    dated by the enrollment's replied_date (else the person's last_replied),
    with the company's icp_status (`north_star` filters dates and ICP).
    F22.11: a row at the canary company is dropped, never counted."""
    from tools.ingest.attio import Attio
    from .accounts import COMPANIES, ENROLLMENTS, PEOPLE
    pos = attio.query(ENROLLMENTS, {'$or': [{'interest_status': v} for v in POSITIVE_INTEREST]
                                    + [{'outcome': v} for v in POSITIVE_OUTCOME]})
    people = attio.query(PEOPLE, {'$or': [{'contact_status': v} for v in POSITIVE_OUTCOME]})
    company_ids = {_ref(r, 'company') for r in pos + people} - {None}
    companies = attio.by_ids(COMPANIES, company_ids)

    def is_canary(cid: str | None) -> bool:
        return Attio.value(companies.get(cid, {}), 'name') == CANARY_COMPANY_NAME

    rows = []
    for e in pos:
        if is_canary(_ref(e, 'company')):
            continue
        rows.append({'person_id': _ref(e, 'person') or Attio.record_id(e),
                     'date': Attio.value(e, 'replied_date') or Attio.value(e, 'ended_date'),
                     'icp': Attio.value(companies.get(_ref(e, 'company'), {}), 'icp_status')})
    for p in people:
        if is_canary(_ref(p, 'company')):
            continue
        rows.append({'person_id': Attio.record_id(p), 'date': Attio.value(p, 'last_replied'),
                     'icp': Attio.value(companies.get(_ref(p, 'company'), {}), 'icp_status')})
    return rows


def attio_enrolled(attio, since: str) -> list[dict]:
    """F22.11: an enrollment at the canary company is dropped, never counted."""
    from tools.ingest.attio import Attio
    from .accounts import COMPANIES, ENROLLMENTS
    recs = attio.query(ENROLLMENTS, {'enrolled_date': {'$gte': since}})
    company_ids = {_ref(e, 'company') for e in recs} - {None}
    companies = attio.by_ids(COMPANIES, company_ids)
    return [{'person_id': _ref(e, 'person') or Attio.record_id(e), 'date': Attio.value(e, 'enrolled_date'),
             'outcome': Attio.value(e, 'outcome'), 'channel': Attio.value(e, 'channel')} for e in recs
            if Attio.value(companies.get(_ref(e, 'company'), {}), 'name') != CANARY_COMPANY_NAME]


# ================================================================ render

def render_vendor_table(usage: dict, balances: dict, openrouter_live: dict | None) -> list[str]:
    head = f"{'Vendor':<24}{'calls':>7}{'finds':>7}{'refus':>7}{'errors':>7}{'$':>8}  |{'calls':>7}{'finds':>7}{'refus':>7}{'errors':>7}{'$':>8}  balance"
    out = ['```', f"{'':<24}{'— last 24h —':^43}  |{'— last 7 days —':^43}", head]
    for v in VENDORS:
        cells = []
        for window, _ in WINDOWS:
            u = usage[window][v]
            usd = u['usd']
            if v == 'openrouter' and openrouter_live:
                usd = openrouter_live['day' if window == '24h' else 'week']
            calls = (str(u['calls']) + ('+' if u['calls_partial'] else '')) if u['calls_known'] else '–'
            finds = '–' if v in ('exa', 'openrouter') else str(u['finds'])
            cells.append(f"{calls:>7}{finds:>7}{u['refusals']:>7}{u['errors']:>7}{usd:>8.2f}")
        bal = balances.get(v)
        btxt = (_money(bal) if bal and bal['ok'] else f"read failed: {bal['detail']}" if bal
                else NO_BALANCE_READ.get(v, '–'))
        if bal and bal['ok'] and bal.get('plan'):
            btxt += f" ({bal['plan']})"
        out.append(f'{LABEL[v]:<24}{cells[0]}  |{cells[1]}  {btxt}')
    if 'inboxkit' in balances:
        b = balances['inboxkit']
        out.append(f"{'InboxKit (mailboxes)':<24}{'':>36}  |{'':>36}  "
                   + (f"{_money(b)}, {b['detail']}" if b['ok'] else f"read failed: {b['detail']}"))
    return out + ['```']


def render(review: dict) -> str:
    L: list[str] = [f"Daily outbound review {review['date']} (as of {review['as_of']})"]
    flags = review['red_flags']
    L.append(f'RED FLAGS ({len(flags)})' if flags else 'Red flags: none')
    L += [f'- {f}' for f in flags]
    L += ['', '*Vendor health*'] + review['vendor_table']
    for note in review['vendor_notes']:
        L.append(f'- {note}')
    ns = review.get('north_star')
    L += ['', '*North star: 100 conversations by 2026-12-31*']
    if ns:
        ahead = 'ahead of' if ns['gap_to_line'] >= 0 else 'behind'
        L.append(f"- {ns['to_date']} conversations to date ({ns['new_7d']} in the last 7 days"
                 + (f", {ns['unclassified']} on accounts not yet ICP-classified" if ns['unclassified'] else '')
                 + f"); the straight line says {ns['pace_line']} by today: {abs(ns['gap_to_line'])} {ahead} it")
        L.append(f"- Need {ns['needed_per_day']}/day ({ns['needed_per_week']}/week) for the {ns['days_left']} days left")
        rate = f"{ns['conversation_rate'] * 100:.1f}%" if ns['conversation_rate'] is not None else 'n/a'
        need = ns['needed_sequenced_per_day']
        L.append(f"- Sequencing {ns['sequenced_per_day_7d']} people/day (last 7 days) vs "
                 + (f"{need}/day needed" if need is not None else 'needed pace n/a (no conversation yet)')
                 + f" at the {rate} conversation rate so far ({ns['to_date']} of {ns['sequenced_people']} "
                   f"sequenced since {ns['sequenced_since']}; replies lag, so the rate runs low)")
    else:
        L.append(f"- not computed: {review['errors'].get('north_star')}")
    L += ['', '*Batches*']
    since, cum = review.get('since'), review.get('cumulative')
    if cum is None:
        L.append(f"- not computed: {review['errors'].get('batches')}")
    else:
        L.append(f"- Since the last review ({review['last_review']}): "
                 + (', '.join(since['batches']) if since and since['batches'] else 'no new batch dispatched'))
        L += _kpi_table(since, cum, review['baseline'])
    L += ['', review['bottleneck']['line']]
    L += ['', '*Open tests*'] + [f'- {t}' for t in review['open_tests'] or ['none listed']]
    if review.get('tables'):
        L += ['', '*Batches since the last review*'] + review['tables']
    if review['errors']:
        L += ['', 'Could not compute:'] + [f'- {k}: {v}' for k, v in review['errors'].items()]
    return '\n'.join(L)


def _kpi_table(since: dict | None, cum: dict, base: dict) -> list[str]:
    def col(s, f):
        return f(s) if s and s['batches'] else '–'

    def acc(k):
        return lambda s: str(s['accounts'][k])

    def pg(k, n=2):
        return lambda s: _fmt(s['per_good'].get(k), n)

    def size(band, k):
        return lambda s: _fmt((s['by_size'].get(band) or {}).get(k))

    def b(k, n=2):
        return _fmt(base.get(k), n)

    rows = [('Batches', lambda s: str(len(s['batches'])), str(len(base.get('batches') or [])) or '–'),
            ('Selected accounts', acc('selected'), b('selected')),
            ('Bad', acc('bad'), b('bad')), ('Empty', acc('empty'), b('empty')), ('Good', acc('good'), b('good')),
            ('Found / good', pg('found'), b('found_per_good')),
            ('  11–50', size('11–50', 'found'), b('found_per_good_11_50')),
            ('  51–250', size('51–250', 'found'), b('found_per_good_51_250')),
            ('Email-contactable / good', pg('contactable'), _fmt(base.get('contactable_per_good'))),
            ('Sequenced / good', pg('sequenced'), _fmt(base.get('sequenced_per_good'))),
            ('  email', pg('seq_email'), '–'), ('  LinkedIn', pg('seq_linkedin'), '–'),
            ('  11–50', size('11–50', 'sequenced'), '–'), ('  51–250', size('51–250', 'sequenced'), '–'),
            ('Sequenced / batch', lambda s: _fmt(s['sequenced_per_batch'], 1), b('sequenced_per_batch', 1)),
            ('Email find rate (ran)', lambda s: _pct(s['rungs']['rate']), _pct(base.get('email_find_rate'))),
            ('$ / sequenced lead', lambda s: _fmt(s['cost_per_sequenced_usd'], 3),
             b('cost_per_sequenced_usd'))]
    out = ['```', f"{'':<26}{'since':>9}{'cumulative':>12}{'baseline':>10}"]
    for label, f, base_value in rows:
        out.append(f'{label:<26}{col(since, f):>9}{col(cum, f):>12}{base_value:>10}')
    out.append('```')
    for name, s in (('since', since), ('cumulative', cum)):
        if s and s['batches'] and s['rungs']['lookups']:
            rr = ' · '.join(f"{r['rung']} {r['finds']}/{r['reached']}"
                            + (f" ({_pct(r['rate'])})" if r['rate'] is not None else '')
                            + ('' if r['measured'] else ' est') for r in s['rungs']['rungs'])
            out.append(f"- Find rate by rung, {name}: {rr} of {s['rungs']['lookups']} lookups that ran")
    return out


def render_slack(review: dict) -> str:
    """The short #alerts post: red flags first, one line per section, the
    two batch tables last."""
    L = [f"*Daily outbound review {review['date']}*"]
    flags = review['red_flags']
    if flags:
        L.append(f':rotating_light: *{len(flags)} red flag(s)*')
        L += [f'• {f}' for f in flags]
    else:
        L.append('Vendors: no red flags')
    ns = review.get('north_star')
    if ns:
        need = ns['needed_sequenced_per_day']
        L.append(f"North star: {ns['to_date']}/100 conversations (line {ns['pace_line']}) · need "
                 f"{ns['needed_per_day']}/day · sequencing {ns['sequenced_per_day_7d']}/day vs "
                 + (f'{need}/day needed' if need is not None else 'n/a needed'))
    s = review.get('since')
    if s and s['batches']:
        pg = s['per_good']
        L.append(f"Since last review: {len(s['batches'])} batches · {s['accounts']['good']} of "
                 f"{s['accounts']['selected']} accounts good · per good: found {_fmt(pg['found'])}, "
                 f"contactable {_fmt(pg['contactable'])}, sequenced {_fmt(pg['sequenced'])} · "
                 f"${_fmt(s['cost_per_sequenced_usd'], 3)}/sequenced lead")
    elif review.get('cumulative'):
        L.append('Since last review: no new batch dispatched')
    L.append(review['bottleneck']['line'])
    if review['open_tests']:
        L.append('Open tests: ' + ' · '.join(review['open_tests']))
    if review['errors']:
        L.append('Not computed: ' + ', '.join(review['errors']))
    if review.get('tables'):
        L += review['tables']
    return '\n'.join(L)


def kpi_block(review: dict) -> str:
    """The dated block for outbound-kpis.md."""
    L = [f"## {review['date']} daily review", '',
         f"Source: `python3 -m tools.planner.daily_review --write` (as of {review['as_of']}); "
         f"since the last review ({review['last_review']}): "
         + (', '.join(review['since']['batches']) if review.get('since') and review['since']['batches']
            else 'no new batch') + '.', '']
    flags = review['red_flags']
    L.append(f'**Vendor red flags ({len(flags)})**' + (':' if flags else ': none'))
    L += [f'- {f}' for f in flags]
    ns = review.get('north_star')
    if ns:
        L += ['', f"**North star**: {ns['to_date']} of {ns['target']} conversations (line {ns['pace_line']}); "
                  f"need {ns['needed_per_day']}/day; sequencing {ns['sequenced_per_day_7d']}/day vs "
                  f"{ns['needed_sequenced_per_day'] if ns['needed_sequenced_per_day'] is not None else 'n/a'}"
                  f"/day needed."]
    if review.get('cumulative'):
        L += ['', '| Metric | Since | Cumulative | Baseline |', '|---|---|---|---|']
        for line in _kpi_table(review.get('since'), review['cumulative'], review['baseline'])[2:]:
            if line == '```':
                break
            label, rest = line[:26].strip(), line[26:].split()
            L.append(f"| {label} | {' | '.join(rest)} |")
        L += [ln for ln in _kpi_table(review.get('since'), review['cumulative'], review['baseline'])
              if ln.startswith('- ')]
    L += ['', review['bottleneck']['line'] + '.']
    if review['open_tests']:
        L += ['', 'Open tests:'] + [f'- {t}' for t in review['open_tests']]
    if review['errors']:
        L += ['', 'Not computed: ' + '; '.join(f'{k}: {v}' for k, v in review['errors'].items())]
    return '\n'.join(L) + '\n'


def insert_block(text: str, block: str, day: str) -> tuple[str | None, str | None]:
    """The KPI file with `block` inserted above the newest dated block
    (newest first). Refuses a second review block for the same day. Pure:
    the caller writes the result in one atomic replace, never the
    truncating read-then-write idiom."""
    if re.search(rf'^## {re.escape(day)} daily review\b', text, flags=re.M):
        return None, f'{KPI_PATH} already has a {day} daily review block'
    m = re.search(r'^## \d{4}-\d{2}-\d{2}', text, flags=re.M)
    if m:
        return text[:m.start()] + block + '\n' + text[m.start():], None
    return text.rstrip('\n') + '\n\n' + block, None


def write_kpi_block(path: str, block: str, day: str) -> str | None:
    """Error text, or None once written. Reads first, writes a temp file
    beside it, checks the old content survived, then replaces atomically."""
    try:
        with open(path, encoding='utf-8') as f:
            old = f.read()
    except OSError as e:
        return f'cannot read {path}: {e}'
    new, why = insert_block(old, block, day)
    if new is None:
        return why
    if len(new) < len(old) + len(block) or old.split('\n## ', 1)[0] not in new:
        return 'refused: the new file would lose content'
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or '.', prefix='.kpis-', suffix='.md')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(new)
    os.replace(tmp, path)
    return None


def write_run_report(root: str, day: str, doc: dict) -> str:
    directory = os.path.join(root, RUNS_DIR)
    os.makedirs(directory, exist_ok=True)
    base = os.path.join(directory, f'{day}-{REPORT_LABEL}')
    path, n = f'{base}.json', 2
    while os.path.exists(path):
        path, n = f'{base}-{n}.json', n + 1
    doc['run_id'] = os.path.basename(path)[:-5]
    with open(path, 'x', encoding='utf-8') as f:
        json.dump(doc, f, indent=2, default=str)
        f.write('\n')
    return path


# ================================================================== build

def build(day: date, *, root: str, env: dict, now: datetime, live: bool = True, attio=None,
          http=_http, batch_verify=None) -> dict:
    """Everything the review shows, as one dict. Each live read is guarded:
    a failure becomes a red flag or an 'errors' entry, never a crash."""
    from . import batch_index
    watchlist = _read_json(os.path.join(root, WATCHLIST_PATH)) or {}
    clock = review_clock(day, now)
    since7 = clock - timedelta(days=7)
    errors: dict = {}
    notes: list[str] = []

    reports = load_reports(root, since7, clock)
    apify_runs, vulnv_id, or_live, balances = None, None, None, {}
    if live:
        balances = read_balances(env, http)
        apify_runs, vulnv_id, err = read_apify_runs(env, since7, http)
        if err:
            notes.append(f'Apify run list unavailable ({err}): Apify/vulnv from run reports only')
        or_live, err = read_openrouter_usage(env, http)
        if err:
            notes.append(f'OpenRouter key usage unavailable ({err}): $ from run reports only')
    usage = {w: vendor_usage(reports, since=clock - delta, apify_runs=apify_runs, vulnv_actor_id=vulnv_id)
             for w, delta in WINDOWS}
    flags = red_flags(usage, balances, watchlist, clock.date())
    if live or batch_verify is not None:
        tab_flags, tab_err = batches_tab_flags(root, clock.date(), batch_verify)
        flags += tab_flags
        if tab_err:
            errors['batches_tab'] = tab_err
    untracked = usage['7d'].pop('_untracked_contact_reports')
    usage['24h'].pop('_untracked_contact_reports')
    if untracked:
        notes.append(f'{untracked} contact report(s) in the 7-day window predate per-vendor telemetry '
                     f'(1600692): their finder calls, refusals and errors are not counted ("+" on calls); '
                     f'finds and $ are')
    hint = apify_unreported_note(usage)
    if hint:
        notes.append(hint)
    notes.append('Icypeas and Enrow show calls only once they are rungs in finder_order; '
                 'OpenRouter $ is the .env key\'s spend for the UTC day / week')

    review = {'date': day.isoformat(), 'as_of': clock.strftime('%Y-%m-%d %H:%M UTC'),
              'red_flags': flags, 'usage': usage, 'balances': balances,
              'vendor_table': render_vendor_table(usage, balances, or_live), 'vendor_notes': notes,
              'baseline': watchlist.get('baseline') or {}, 'errors': errors}

    if attio is None and live:
        try:
            from tools.ingest.attio import Attio
            attio = Attio(api_key=env.get('ATTIO_API_KEY'), dry_run=True)
        except Exception as e:  # noqa: BLE001
            errors['attio'] = f'{type(e).__name__}: {e}'

    ns_cfg = watchlist.get('north_star') or {}
    review['north_star'] = None
    if attio is not None:
        try:
            convs = attio_conversations(attio)
            enrolled = attio_enrolled(attio, ns_cfg.get('count_from', '2026-09-01'))
            review['north_star'] = north_star(convs, enrolled, clock.date(), ns_cfg)
        except Exception as e:  # noqa: BLE001
            errors['north_star'] = f'{type(e).__name__}: {str(e)[:200]}'

    loop = discover_batches(root)
    prev = last_review(root, day.isoformat())
    covered = set(prev['batches_covered']) if prev else set((watchlist.get('baseline') or {}).get('batches') or [])
    review['last_review'] = (prev['review_date'] if prev else
                             f"the {(watchlist.get('baseline') or {}).get('date', '?')} baseline")
    all_batches = legacy_batches(root, watchlist) + loop
    new = [b for b in loop if b['label'] not in covered]
    review['batches_covered'] = [b['label'] for b in all_batches]
    review['since'] = review['cumulative'] = None
    review['tables'] = []
    if attio is not None:
        try:
            ids = [i for b in all_batches for i in b['selected_ids']]
            stats = attio_account_stats(attio, ids, clock.date())
            rows = {b['label']: batch_index.build_row(b['label'], plan_date=b['plan_date'], today=b['run_date'],
                                                      root=root) for b in loop}
            contact = {b['label']: batch_contact_docs(root, b['label']) for b in loop}
            cum_docs = [d for b in loop for d in contact[b['label']]]
            find_rate = rung_rates(cum_docs)['rate']

            def spend(bs):
                vals = [((rows[b['label']].get('spend_usd') or {}).get('total')) for b in bs if b['loop']]
                return sum(v or 0 for v in vals) if bs and all(b['loop'] for b in bs) else None
            cum_loop = [b for b in all_batches if b['loop']]
            review['cumulative'] = batch_section(all_batches, stats,
                                                 cum_docs, None, find_rate)
            # $ per sequenced lead: loop batches only (their spend is in their run reports).
            loop_section = batch_section(cum_loop, stats, cum_docs, spend(cum_loop), find_rate)
            review['cumulative']['cost_per_sequenced_usd'] = loop_section['cost_per_sequenced_usd']
            review['cumulative']['spend_usd'] = loop_section['spend_usd']
            review['since'] = batch_section(new, stats, [d for b in new for d in contact[b['label']]],
                                            spend(new), find_rate)
            plans = [_read_json(os.path.join(root, RUNS_DIR, f"{b['plan_date']}-{b['label']}-final-plan.json")) or {}
                     for b in new]
            if new:
                review['tables'] = plan_tables(plans, [rows[b['label']].get('listing_groups') for b in new])
        except Exception as e:  # noqa: BLE001
            errors['batches'] = f'{type(e).__name__}: {str(e)[:200]}'
    elif 'attio' not in errors:
        errors['batches'] = 'no Attio client (--offline)'
        errors['north_star'] = 'no Attio client (--offline)'

    focus = review['since'] if review.get('since') and review['since']['batches'] else review.get('cumulative')
    review['bottleneck'] = bottleneck(stage_values(focus) if focus else {}, review['baseline'])
    review['open_tests'] = open_tests_lines(watchlist.get('open_tests') or [], clock.date())
    return review


def run(day: date, *, root: str = '.', write: bool = False, slack: bool = False, live: bool = True,
        attio=None, http=_http, opener=None, now: datetime | None = None, env: dict | None = None,
        report: bool = True, batch_verify=None) -> tuple[int, dict]:
    started = datetime.now(timezone.utc)
    now = now or started
    env = env if env is not None else load_env(root)
    review = build(day, root=root, env=env, now=now, live=live, attio=attio, http=http,
                   batch_verify=batch_verify)
    text = render(review)
    result = {'text': text, 'kpi_written': False, 'kpi_error': None, 'slack': None, 'path': None}
    if write:
        result['kpi_error'] = write_kpi_block(os.path.join(root, KPI_PATH), kpi_block(review), review['date'])
        result['kpi_written'] = result['kpi_error'] is None
    if slack:
        from tools.linkedin.daily import notify_slack
        res = notify_slack(render_slack(review), token=env.get('SLACK_BOT_TOKEN', ''),
                           channel=env.get('SLACK_ALERTS_CHANNEL', ''), opener=opener)
        result['slack'] = {'ok': bool(res.get('ok')), 'status': res.get('status'), 'error': res.get('error')}
    if report:
        doc = {'tool': 'planner', 'label': REPORT_LABEL, 'started': started.isoformat().replace('+00:00', 'Z'),
               'ended': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
               'review_date': review['date'], 'applied': bool(write or slack),
               'kpi_written': result['kpi_written'], 'kpi_error': result['kpi_error'], 'slack': result['slack'],
               'batches_covered': review['batches_covered'],
               'since_last_review': (review.get('since') or {}).get('batches'),
               'review': {k: v for k, v in review.items() if k not in ('vendor_table',)}, 'text': text}
        result['path'] = write_run_report(root, review['date'], doc)
    ok = result['kpi_error'] is None and (not slack or result['slack']['ok'])
    result['review'] = review
    return (0 if ok else 1), result


def main(argv=None, *, opener=None) -> int:
    parser = argparse.ArgumentParser(prog='python3 -m tools.planner.daily_review',
                                     description='The daily outbound review; prints only unless --write/--slack.')
    parser.add_argument('--date', help='YYYY-MM-DD, default today (UTC)')
    parser.add_argument('--write', action='store_true', help=f'append a dated block to {KPI_PATH}')
    parser.add_argument('--slack', action='store_true', help='post the short summary to #alerts')
    parser.add_argument('--root', default='.', help='repo root to read run files from (default: cwd)')
    parser.add_argument('--offline', action='store_true', help='no vendor or Attio reads (run reports only)')
    parser.add_argument('--no-report', action='store_true', help='do not write the run report')
    args = parser.parse_args(argv)
    day = date.fromisoformat(args.date) if args.date else datetime.now(timezone.utc).date()
    code, result = run(day, root=args.root, write=args.write, slack=args.slack, live=not args.offline,
                       opener=opener, report=not args.no_report)
    print(result['text'])
    if result['path']:
        print(f"\nrun report: {result['path']}", file=sys.stderr)
    if args.write:
        print(f"kpi block: {'written' if result['kpi_written'] else 'NOT written: ' + str(result['kpi_error'])}",
              file=sys.stderr)
    if result['slack'] is not None:
        print('slack: ' + ('posted' if result['slack']['ok'] else f"NOT delivered ({result['slack']['error']})"),
              file=sys.stderr)
    return code


if __name__ == '__main__':
    from tools import observe  # code failures -> Better Stack (2026-10-19)
    sys.exit(observe.run(main, tool='planner.daily_review'))
