#!/usr/bin/env python3
"""A Cursor round's scorecard: cost, speed and output, from an exported
usage-events JSON plus the round's files on main. Read-only: no network, no
writes (cost research and plan: context/research/cursor-cost-*-2026-10-24.md).

    cursor_cost.py --events EVENTS.json --label oct19a [--agent bc-e3ab64fb]
    cursor_cost.py --events EVENTS.json --baseline [--label oct25a]

EVENTS.json: a list of [timestamp_ms, model, kind, total_tokens,
cache_read_tokens, output_tokens, charged_cents, conversationId,
requestsCosts], one row per billed request, as the main session exports it from
the logged-in dashboard (README, "Measuring a round's Cursor cost").

Attribution:
- The round is ONE cloud-agent conversation (bc-...). --agent names it (a
  prefix is enough); without it, the bc- conversation with the most events in
  the 15 minutes after each of the round state's waves[].at is taken.
- Each subagent job bills as one event stamped at its wave's start
  (2026-10-24: 284 of 284 jobs). In each wave window the first <jobs> events
  that are not on the conversation's first-turn model are the wave's jobs; a
  wave of one kind is exact, a mixed wave is split by the typical $ per job of
  each kind (KIND_WEIGHT, from the research's fit). Everything else in the
  conversation is the round agent.

--baseline prints oct19a, oct21c, oct22a and oct22b side by side (plus
--label, with Luka's bar checked against the baseline median: Cursor $ per
person sent down, wall time at most +15%, every quality metric at least the
baseline's).
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import statistics
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.environ.get('ROUND_ROOT') or os.path.join(HERE, '..', '..', '..', '..'))
RUNS = 'tools/planner/runs'
RESEARCH = 'tools/research/runs'
BASELINE = ('oct19a', 'oct21c', 'oct22a', 'oct22b')
WAVE_WINDOW_S = 15 * 60
PHASES = ('listings', 'openers', 'identify', 'email1', 'write', 'verify1', 'judge')
PHASE_NAME = {'listings': 'listings', 'openers': 'openers (retired 2026-10-26)', 'identify': 'identify',
              'email1': 'email1-writer', 'write': 'hook-writer', 'verify1': 'email1-verifier',
              'judge': 'hook-judge', 'agent': 'round agent'}
# Typical $ per job (cursor-cost-research-2026-10-24 §2, least-squares over 78 waves,
# all from before ORC-CUR): only the split of a mixed wave uses them. email1 and verify1
# have no measured waves yet (ORC-CUR, 2026-10-26) -- ESTIMATE, carried over from the
# kinds they replace (openers and the old judge pass) until a real round reruns the fit.
KIND_WEIGHT = {'listings': 3.1, 'identify': 2.5, 'judge': 2.5, 'write': 2.1, 'openers': 1.5,
               'email1': 1.5, 'verify1': 2.5}   # ESTIMATE
SPEED_BAR = 1.15


# ------------------------------------------------------------------ files

def full(p: str) -> str:
    p = re.sub(r'^/workspace/', '', p or '')
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def readj(p: str, default=None):
    try:
        with open(full(p)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def ts(s: str | None) -> float | None:
    if not s:
        return None
    return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp()


def label_of(x: str) -> str:
    return x if x.startswith('cursor-') else f'cursor-{x}'


def round_state(label: str) -> tuple[str, dict]:
    hits = sorted(glob.glob(os.path.join(ROOT, RUNS, f'*-{label}-round-state.json')))
    if not hits:
        raise SystemExit(f'no round state for {label} under {RUNS}')
    return hits[-1], readj(hits[-1], {})


def log_times(label: str) -> list[tuple[float, str]]:
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, RUNS, f'*-{label}-round.log'))):
        for line in open(p, errors='replace'):
            m = re.match(r'^\[(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)\] (.*)', line)
            if m:
                out.append((ts(m.group(1)), m.group(2).strip()))
    return out


# ------------------------------------------------------------------ cost

def pick_agent(events: list, rs: dict, prefix: str | None) -> str | None:
    convs = {e[7] for e in events if isinstance(e[7], str) and e[7].startswith('bc-')}
    if prefix:
        hit = sorted(c for c in convs if c.startswith(prefix))
        return hit[0] if hit else None
    waves = [ts(w['at']) for w in rs.get('waves') or []]
    if not waves:
        return None
    score: dict[str, int] = {}
    for e in events:
        c, t = e[7], e[0] / 1000
        if c in convs and any(0 <= t - w < WAVE_WINDOW_S for w in waves):
            score[c] = score.get(c, 0) + 1
    return max(score, key=lambda c: (score[c], c)) if score else None


def cost(events: list, rs: dict, agent: str) -> dict:
    ev = sorted((e for e in events if e[7] == agent), key=lambda e: e[0])
    first_model = ev[0][1] if ev else None
    used: set[int] = set()
    phase = {k: 0.0 for k in PHASES + ('agent',)}
    jobs_billed = 0
    for w in rs.get('waves') or []:
        start, jobs = ts(w['at']), w.get('jobs') or []
        cands = [i for i, e in enumerate(ev) if i not in used and 0 <= e[0] / 1000 - start < WAVE_WINDOW_S]
        cands.sort(key=lambda i: (ev[i][1] == first_model, ev[i][0]))     # other model first, then time
        mine = cands[:len(jobs)]
        used.update(mine)
        jobs_billed += len(mine)
        usd = sum(ev[i][6] for i in mine) / 100
        weights = {}
        for j in jobs:
            weights[j['kind']] = weights.get(j['kind'], 0) + KIND_WEIGHT.get(j['kind'], 2.0)
        tot = sum(weights.values()) or 1
        for k, wt in weights.items():
            phase[k if k in phase else 'agent'] += usd * wt / tot
    phase['agent'] += sum(e[6] for i, e in enumerate(ev) if i not in used) / 100
    models: dict[str, dict] = {}
    for i, e in enumerate(ev):
        cls = 'subagent' if i in used else 'round agent'
        m = models.setdefault(f'{cls}: {e[1]}', {'events': 0, 'total': 0, 'cache': 0, 'out': 0, 'usd': 0.0, 'rows': []})
        m['events'] += 1
        m['total'] += e[3]
        m['cache'] += e[4]
        m['out'] += e[5]
        m['usd'] += e[6] / 100
        m['rows'].append((e[4], max(e[3] - e[4] - e[5], 0), e[5], e[6] / 100))
    for m in models.values():
        m['rates'] = fit_rates(m.pop('rows'))
    return {'agent': agent, 'usd': sum(e[6] for e in ev) / 100, 'events': len(ev), 'jobs_billed': jobs_billed,
            'jobs': sum(len(w.get('jobs') or []) for w in rs.get('waves') or []), 'phase': phase, 'models': models,
            'tokens': sum(e[3] for e in ev)}


def fit_rates(rows: list[tuple[int, int, int, float]]) -> tuple[float, float, float] | None:
    """$ per 1M (cache read, uncached input, output) by least squares; None
    when the rows cannot pin three prices down."""
    if len(rows) < 3:
        return None
    A = [[0.0] * 3 for _ in range(3)]
    b = [0.0] * 3
    for c, i, o, usd in rows:
        x = (c / 1e6, i / 1e6, o / 1e6)
        for r in range(3):
            b[r] += x[r] * usd
            for k in range(3):
                A[r][k] += x[r] * x[k]
    try:
        return tuple(solve3(A, b))
    except ZeroDivisionError:
        return None


def solve3(A, b):
    M = [row[:] + [v] for row, v in zip(A, b)]
    for c in range(3):
        p = max(range(c, 3), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-12:
            raise ZeroDivisionError
        M[c], M[p] = M[p], M[c]
        for r in range(3):
            if r != c:
                f = M[r][c] / M[c][c]
                M[r] = [a - f * bb for a, bb in zip(M[r], M[c])]
    return [M[r][3] / M[r][r] for r in range(3)]


# ------------------------------------------------------------------ speed and output

def speed(label: str, rs: dict) -> dict:
    created = ts(rs.get('created'))
    rep = rs.get('report') or {}
    waiting = ts(rep.get('written') or rep.get('drafted'))
    logs = log_times(label)
    waves = []
    for n, w in enumerate(rs.get('waves') or [], 1):
        at = ts(w['at'])
        own = next((i for i, (t, msg) in enumerate(logs) if msg.startswith(f'wave {n}:')), None)
        after = [t for t, _ in (logs[own + 1:] if own is not None else logs) if t > at]
        end = after[0] if after else None
        kinds = sorted({j['kind'] for j in w.get('jobs') or []}, key=lambda k: PHASES.index(k) if k in PHASES else 9)
        waves.append({'n': n, 'kinds': kinds, 'jobs': len(w.get('jobs') or []),
                      'prompts': sum(len(j.get('prompts') or []) for j in w.get('jobs') or []),
                      'min': (end - at) / 60 if end else None})
    d = rs.get('dispatch') or {}
    pushes = [(ts(x.get('approved_at')), ts(x.get('at'))) for x in d.values() if x.get('at') and x.get('approved_at')]
    first_ok = ts((rs.get('approval') or {}).get('at'))
    last = max((b for _, b in pushes), default=None)
    by_kind = {}
    for w in waves:
        for k in w['kinds']:
            if w['min'] is not None:
                by_kind[k] = by_kind.get(k, 0) + w['min']
    return {'wall_min': (waiting - created) / 60 if created and waiting else None, 'waves': waves,
            'wave_min_by_kind': by_kind,
            'dispatch_min': sum(b - a for a, b in pushes) / 60 if pushes else None,
            'approval_to_last_push_min': (last - first_ok) / 60 if last and first_ok else None}


def report_rows(label: str) -> dict:
    hits = sorted(glob.glob(os.path.join(ROOT, RUNS, f'*-{label}-round-report.md')))
    if not hits:
        return {}
    text = open(hits[-1]).read()
    rows = {m.group(1).strip(): m.group(2).strip() for m in re.finditer(r'^\| ([^|]+) \| ([^|]+) \|$', text, re.M)}
    flags = 0
    m = re.search(r'Research flags[^\n]*\n\n((?:\|[^\n]*\n)+)', text)
    if m:
        flags = max(0, len(m.group(1).strip().splitlines()) - 2)
    rows['_research_flags'] = flags
    return rows


def num(s) -> float | None:
    m = re.match(r'\s*\$?([\d,.]+)', str(s or ''))
    return float(m.group(1).replace(',', '')) if m else None


def output(label: str, rs: dict) -> dict:
    per_batch, li_sent = {}, 0
    with_days_need = need = with_days = researched = 0
    verdicts = {'pass': 0, 'rewrite': 0, 'hold': 0}
    for b in rs.get('batches') or []:
        d = (rs.get('dispatch') or {}).get(b) or {}
        per_batch[b] = (d.get('pushed'), d.get('held'))
        s = readj((rs.get('state_paths') or {}).get(b, ''), {}) or {}
        m = re.search(r'(\d+) of \d+ LinkedIn picks approved and queued', s.get('linkedin_queue_tail') or '')
        li_sent += int(m.group(1)) if m else 0
        cats = {}
        for f in s.get('facts') or []:
            for r in (readj(f, {}) or {}).get('facts') or []:
                if r.get('name') == 'listing_category':
                    cats[r.get('account_id')] = r.get('value')
        researched += len(cats)
        with_days += sum(1 for v in cats.values() if v == 'with_days')
        D, B = s.get('plan_date'), s.get('B')
        nf = next((readj(f'{RUNS}/{D}-{B}-{k}-facts-needed.json') for k in ('final2', 'final')
                   if os.path.exists(full(f'{RUNS}/{D}-{B}-{k}-facts-needed.json'))), []) or []
        ids = {r.get('account_id') for r in nf}
        need += len(ids)
        with_days_need += sum(1 for a in ids if cats.get(a) == 'with_days')
        rid = ((s.get('writes') or {}).get('hooks') or {}).get('run_id')
        for f in glob.glob(os.path.join(ROOT, RESEARCH, f'{rid}/responses/judge-*.json')) if rid else []:
            for p in (readj(f, {}) or {}).get('people') or []:
                if p.get('verdict') in verdicts:
                    verdicts[p['verdict']] += 1
    rows = report_rows(label)
    accounts, emails = num(rows.get('Accounts')), num(rows.get('Email picks with a verified email'))
    pushed = sum(p or 0 for p, _ in per_batch.values())
    return {'per_batch': per_batch, 'pushed': pushed, 'held': sum(h or 0 for _, h in per_batch.values()),
            'linkedin_sent': li_sent, 'with_days': with_days, 'researched': researched,
            'with_days_need': with_days_need, 'need': need, 'verdicts': verdicts,
            'rule_breakers': ((rs.get('rule_rejects') or {}).get('hits') or 0),
            'research_flags': rows.get('_research_flags', 0),
            'accounts': accounts, 'emails': emails,
            'emails_per_account': emails / accounts if accounts and emails is not None else None}


def scorecard(label: str, events: list, agent_prefix: str | None = None) -> dict:
    L = label_of(label)
    path, rs = round_state(L)
    agent = pick_agent(events, rs, agent_prefix)
    c = cost(events, rs, agent) if agent else None
    o = output(L, rs)
    return {'label': L, 'state': os.path.relpath(path, ROOT), 'cost': c, 'speed': speed(L, rs), 'out': o,
            'usd_per_person': (c['usd'] / o['pushed']) if c and o['pushed'] else None}


# ------------------------------------------------------------------ print

def f(v, fmt='{:.2f}', none='–'):
    return none if v is None else fmt.format(v)


def pct(a, b):
    return f'{a}/{b} ({100 * a / b:.0f}%)' if b else f'{a}/{b}'


def rows_of(sc: dict) -> list[tuple[str, str, float | None, str]]:
    """(section, name, comparable number, shown text); the number is what the bar compares."""
    c, s, o = sc['cost'] or {}, sc['speed'], sc['out']
    out = [('cost', 'Cursor $ total', c.get('usd'), f(c.get('usd'), '${:.2f}')),
           ('cost', 'Cursor $ per person sent', sc['usd_per_person'], f(sc['usd_per_person'], '${:.2f}')),
           ('cost', 'tokens (M)', (c.get('tokens') or 0) / 1e6 if c else None,
            f((c.get('tokens') or 0) / 1e6 if c else None, '{:.1f}'))]
    for k in PHASES + ('agent',):
        v = (c.get('phase') or {}).get(k) if c else None
        out.append(('cost', f'$ {PHASE_NAME[k]}', v, f(v, '${:.2f}')))
    out += [('speed', 'wall: launch -> WAITING FOR APPROVAL (min)', s['wall_min'], f(s['wall_min'], '{:.0f}'))]
    for k in PHASES:
        v = s['wave_min_by_kind'].get(k)
        out.append(('speed', f'waves with {PHASE_NAME[k]} (min)', v, f(v, '{:.0f}')))
    out += [('speed', 'listings waves', sum(1 for w in s['waves'] if 'listings' in w['kinds']),
             str(sum(1 for w in s['waves'] if 'listings' in w['kinds']))),
            ('speed', 'dispatch: pushing (min, all batches)', s['dispatch_min'], f(s['dispatch_min'], '{:.0f}')),
            ('speed', 'dispatch: approval -> last push (min)', s['approval_to_last_push_min'],
             f(s['approval_to_last_push_min'], '{:.0f}'))]
    pb = ' '.join(f"{b}:{p if p is not None else '–'}" for b, (p, _) in o['per_batch'].items())
    v = o['verdicts']
    judged = sum(v.values())
    out += [('output', 'people sent (pushed)', o['pushed'], f"{o['pushed']} ({pb})"),
            ('output', 'LinkedIn sent (queued)', o['linkedin_sent'], str(o['linkedin_sent'])),
            ('output', 'listing with a day count / planned accounts', o['with_days_need'] / o['need'] if o['need'] else None,
             pct(o['with_days_need'], o['need'])),
            ('output', 'listing with a day count / researched accounts', o['with_days'] / o['researched']
             if o['researched'] else None, pct(o['with_days'], o['researched'])),
            ('output', 'hooks judged pass', v['pass'] / judged if judged else None, pct(v['pass'], judged)),
            ('output', 'hooks judged rewrite', v['rewrite'] / judged if judged else None, pct(v['rewrite'], judged)),
            ('output', 'hooks judged hold', v['hold'] / judged if judged else None, pct(v['hold'], judged)),
            ('output', 'holds before approval (rule-breakers + research flags)',
             o['rule_breakers'] + o['research_flags'], f"{o['rule_breakers']} + {o['research_flags']}"),
            ('output', 'held at dispatch', o['held'], str(o['held'])),
            ('output', 'emails found per account', o['emails_per_account'],
             f"{f(o['emails_per_account'])} ({f(o['emails'], '{:.0f}')}/{f(o['accounts'], '{:.0f}')})")]
    return out


# which way is better, for Luka's bar: +1 higher, -1 lower, 0 not judged
BETTER = {'Cursor $ total': -1, 'Cursor $ per person sent': -1, 'tokens (M)': -1,
          'wall: launch -> WAITING FOR APPROVAL (min)': -1,
          'people sent (pushed)': 1, 'listing with a day count / planned accounts': 1,
          'hooks judged pass': 1, 'emails found per account': 1}


def print_one(sc: dict) -> None:
    c = sc['cost']
    print(f"ROUND {sc['label']}  (state {sc['state']})")
    if not c:
        print('  cost: no bc- conversation matched this round in the events file (pass --agent)')
    else:
        print(f"  agent {c['agent']}: {c['events']} events, {c['jobs_billed']} of {c['jobs']} subagent jobs billed")
    sec = None
    for s_, name, _, shown in rows_of(sc):
        if s_ != sec:
            print(f'\n  {s_.upper()}')
            sec = s_
        print(f'    {name:<58} {shown}')
    if c:
        print('\n  MODEL / PRICE PER EVENT CLASS ($ per 1M: cache read / uncached input / output, fitted)')
        for k, m in sorted(c['models'].items()):
            r = m['rates']
            rates = ' / '.join(f'{x:.2f}' for x in r) if r else 'too few events to fit'
            print(f"    {k:<36} {m['events']:>3} events  {m['total'] / 1e6:6.1f}M tok  ${m['usd']:7.2f}  {rates}")
    print('\n  WAVES')
    for w in sc['speed']['waves']:
        print(f"    wave {w['n']}: {'+'.join(PHASE_NAME[k] for k in w['kinds'])}, {w['jobs']} jobs, "
              f"{w['prompts']} prompts, {f(w['min'], '{:.0f} min')}")


def print_side(cards: list[dict], test: dict | None) -> None:
    cols = [c['label'].replace('cursor-', '') for c in cards]
    table = [rows_of(c) for c in cards]
    head = f"{'':<58}" + ''.join(f'{x:>16}' for x in cols)
    if test:
        head += f"{'base median':>16}{test['label'].replace('cursor-', ''):>16}  bar"
    print(head)
    sec = None
    for i, (s_, name, _, _) in enumerate(table[0]):
        if s_ != sec:
            print(s_.upper())
            sec = s_
        line = f'  {name:<56}' + ''.join(f'{cell(t[i][3]):>16}' for t in table)
        if test:
            vals = [t[i][2] for t in table if t[i][2] is not None]
            med = statistics.median(vals) if vals else None
            mine = rows_of(test)[i]
            shown = (f(med * 100, '{:.0f}%') if med is not None else '–') if ratio_row(name) else f(med, '{:.2f}')
            line += f"{shown:>16}{cell(mine[3]):>16}  {verdict(name, mine[2], med)}"
        print(line)


def ratio_row(name: str) -> bool:
    return name.startswith('hooks judged') or name.startswith('listing with')


def cell(shown: str) -> str:
    """A side-by-side cell: '142 (b1:27 ...)' -> '142', '12/62 (19%)' -> '12/62 19%'."""
    m = re.match(r'^(\d+/\d+) \((\d+%)\)$', shown)
    if m:
        return f'{m.group(1)} {m.group(2)}'
    return shown.split(' (')[0][:15]


def verdict(name: str, v, med) -> str:
    if v is None or med is None:
        return ''
    if name == 'wall: launch -> WAITING FOR APPROVAL (min)':
        return 'PASS' if v <= med * SPEED_BAR else 'FAIL (over +15%)'
    d = BETTER.get(name, 0)
    if not d:
        return ''
    ok = v < med if name.startswith('Cursor $') or name.startswith('tokens') else (v >= med if d > 0 else v <= med)
    return 'PASS' if ok else 'FAIL'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--events', required=True, help='usage-events JSON (list of rows)')
    ap.add_argument('--label', help='round label, e.g. oct19a or cursor-oct19a')
    ap.add_argument('--agent', help='the round agent bc- id (a prefix is enough)')
    ap.add_argument('--baseline', action='store_true', help=f"side by side with {', '.join(BASELINE)}")
    ap.add_argument('--json', action='store_true', help='print the scorecard(s) as JSON')
    a = ap.parse_args(argv)
    events = readj(a.events)
    if not isinstance(events, list):
        print(f'{a.events}: not a list of usage events', file=sys.stderr)
        return 1
    if not a.label and not a.baseline:
        ap.error('give --label, --baseline, or both')
    test = scorecard(a.label, events, a.agent) if a.label else None
    if a.baseline:
        cards = [scorecard(x, events) for x in BASELINE if label_of(x) != (test or {}).get('label')]
        if a.json:
            print(json.dumps({'baseline': cards, 'round': test}, indent=1, default=str))
        else:
            print_side(cards, test)
        return 0
    if a.json:
        print(json.dumps(test, indent=1, default=str))
    else:
        print_one(test)
    return 0


if __name__ == '__main__':
    sys.exit(main())
