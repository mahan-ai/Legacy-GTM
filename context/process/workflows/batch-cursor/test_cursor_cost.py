"""Offline tests for cursor_cost.py: a synthetic round (state, log, report,
batch state, facts, judge responses) in a temp root and a hand-made events
list. On the real files, oct19a must come out at the research doc's $100.0,
$0.70 per person sent (checked when the repo's events export is present).

    python3 context/process/workflows/batch-cursor/test_cursor_cost.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
FAILURES: list[str] = []


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


def load(root: str | None):
    if root:
        os.environ['ROUND_ROOT'] = root
    else:
        os.environ.pop('ROUND_ROOT', None)
    spec = importlib.util.spec_from_file_location(f'cursor_cost_{id(root)}', os.path.join(HERE, 'cursor_cost.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def ms(s: str) -> int:
    return int(datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc).timestamp() * 1000)


def put(root, rel, obj):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w') as f:
        f.write(obj if isinstance(obj, str) else json.dumps(obj))


def fixture(root):
    R, D, L = 'tools/planner/runs', '2026-10-06', 'cursor-t1a'
    job = lambda n, kind, k: {'n': n, 'subagent': f'batch-{kind}', 'batch': f'{L}-b1', 'kind': kind,
                              'prompts': [f'p{n}-{i}.md' for i in range(k)]}
    rs = {'label': L, 'batches': ['b1'], 'created': '2026-10-19T10:00:00Z',
          'state_paths': {'b1': f'{R}/{D}-{L}-b1-cursor-state.json'},
          'waves': [{'at': '2026-10-19T10:30:00Z', 'jobs': [job(1, 'listings', 2), job(2, 'listings', 1)]},
                    {'at': '2026-10-19T11:00:00Z', 'jobs': [job(1, 'openers', 1), job(2, 'identify', 1)]}],
          'report': {'written': '2026-10-19T11:40:00Z'},
          'approval': {'at': '2026-10-19T12:00:00Z'},
          'dispatch': {'b1': {'pushed': 20, 'held': 2, 'approved_at': '2026-10-19T12:01:00Z',
                              'at': '2026-10-19T12:05:00Z'}},
          'rule_rejects': {'hits': 1}}
    put(root, f'{R}/{D}-{L}-round-state.json', rs)
    put(root, f'{R}/{D}-{L}-round.log', '[2026-10-19T10:30:00Z] wave 1: 2 jobs, 3 prompts\n'
        '[2026-10-19T10:50:00Z] b1: launched contact (pid 1, attempt 1)\n'
        '[2026-10-19T11:00:00Z] wave 2: 2 jobs, 2 prompts\n'
        '[2026-10-19T11:12:00Z] b1: launched hooks-write (pid 2, attempt 1)\n')
    put(root, f'{R}/{D}-{L}-round-report.md', '## Hold these before approving\n\n'
        'Research flags (identify notes):\n\n| Batch | Person |\n|---|---|\n| b1 | A |\n| b1 | B |\n\n'
        '| Measure | Result |\n|---|---|\n| Accounts | 25 |\n| Email picks with a verified email | 30 |\n')
    put(root, f'{R}/{D}-{L}-b1-cursor-state.json', {
        'plan_date': D, 'B': f'{L}-b1', 'facts': ['/workspace/tools/research/runs/f1-facts.json'],
        'writes': {'hooks': {'run_id': 'h1'}},
        'linkedin_queue_tail': 'x\ncursor-t1a-b1: 3 of 5 LinkedIn picks approved and queued'})
    put(root, 'tools/research/runs/f1-facts.json', {'facts': [
        {'account_id': 'a1', 'name': 'listing_category', 'value': 'with_days'},
        {'account_id': 'a2', 'name': 'listing_category', 'value': 'no_days'},
        {'account_id': 'a3', 'name': 'listing_category', 'value': 'with_days'},
        {'account_id': 'a1', 'name': 'listing_name', 'value': '1 Main St'}]})
    put(root, f'{R}/{D}-{L}-b1-final-facts-needed.json', [{'account_id': 'a1'}, {'account_id': 'a2'}])
    put(root, 'tools/research/runs/h1/responses/judge-01.json',
        {'people': [{'verdict': 'pass'}, {'verdict': 'pass'}, {'verdict': 'rewrite'}, {'verdict': 'hold'}]})
    A, X = 'bc-aaaa1111', 'bc-bbbb2222'
    ev = lambda t, model, usd, conv=A: [ms(t), model, 'INCLUDED', 1_000_000, 900_000, 10_000, usd * 100, conv, 1]
    events = [ev('2026-10-19T10:00:30Z', 'grok-4.7-high-fast', 2.0),     # round agent turn 1
              ev('2026-10-19T10:30:40Z', 'grok-4.7', 5.0),               # wave 1 jobs
              ev('2026-10-19T10:30:41Z', 'grok-4.7', 3.0),
              ev('2026-10-19T11:00:20Z', 'grok-4.7', 1.5),               # wave 2: openers + identify
              ev('2026-10-19T11:00:21Z', 'grok-4.7', 2.5),
              ev('2026-10-19T12:00:30Z', 'grok-4.7-high-fast', 1.0),     # dispatch turn
              ev('2026-10-19T10:31:00Z', 'grok-bot-automation', 0.2, 'sand-x'),
              ev('2026-10-19T10:31:00Z', 'grok-4.7', 9.0, X)]            # another agent, one event in a window
    return events, A


def test_synthetic():
    with tempfile.TemporaryDirectory() as root:
        events, A = fixture(root)
        cc = load(root)
        sc = cc.scorecard('t1a', events)
        c, s, o = sc['cost'], sc['speed'], sc['out']
        check('the round agent is the bc- conversation with the most wave events', c['agent'], A)
        check('total $ is the whole conversation', round(c['usd'], 2), 15.0)
        check('every job billed', (c['jobs_billed'], c['jobs']), (4, 4))
        check('listings: a single-kind wave, exact', round(c['phase']['listings'], 2), 8.0)
        w = cc.KIND_WEIGHT
        check('a mixed wave split by the kind weights',
              (round(c['phase']['openers'], 4), round(c['phase']['identify'], 4)),
              (round(4.0 * w['openers'] / (w['openers'] + w['identify']), 4),
               round(4.0 * w['identify'] / (w['openers'] + w['identify']), 4)))
        check('round agent = the rest', round(c['phase']['agent'], 2), 3.0)
        check('$ per person sent = $ / pushed', round(sc['usd_per_person'], 2), 0.75)
        check('--agent picks a conversation by prefix', cc.scorecard('t1a', events, 'bc-bbbb')['cost']['usd'], 9.0)
        check('wall: created -> report written', s['wall_min'], 100.0)
        check('wave minutes from the round log', [x['min'] for x in s['waves']], [20.0, 12.0])
        check('dispatch pushing minutes', s['dispatch_min'], 4.0)
        check('people sent, LinkedIn sent', (o['pushed'], o['held'], o['linkedin_sent']), (20, 2, 3))
        check('listing day counts: planned and researched', (o['with_days_need'], o['need'], o['with_days'],
              o['researched']), (1, 2, 2, 3))
        check('judge verdicts', o['verdicts'], {'pass': 2, 'rewrite': 1, 'hold': 1})
        check('holds before approval', (o['rule_breakers'], o['research_flags']), (1, 2))
        check('emails per account', o['emails_per_account'], 1.2)
        check('bar: wall within +15% passes, beyond fails',
              (cc.verdict('wall: launch -> WAITING FOR APPROVAL (min)', 114, 100),
               cc.verdict('wall: launch -> WAITING FOR APPROVAL (min)', 116, 100)), ('PASS', 'FAIL (over +15%)'))
        check('bar: $ per person must go down', (cc.verdict('Cursor $ per person sent', 0.5, 1.0),
              cc.verdict('Cursor $ per person sent', 1.0, 1.0)), ('PASS', 'FAIL'))
        check('bar: quality at least the baseline', (cc.verdict('hooks judged pass', 0.7, 0.7),
              cc.verdict('hooks judged pass', 0.6, 0.7)), ('PASS', 'FAIL'))
        rates = cc.fit_rates([(1e6, 0, 0, 1.0), (0, 1e6, 0, 4.0), (0, 0, 1e6, 12.0), (2e6, 1e6, 1e5, 7.2)])
        check('price fit recovers $/1M', tuple(round(x, 2) for x in rates), (1.0, 4.0, 12.0))
        check('main prints a scorecard', cc.main(['--events', os.path.join(root, 'ev.json'), '--label', 't1a'])
              if put(root, 'ev.json', events) is None else None, 0)


def test_email1_verify1_phases():
    """ORC-CUR: email1 and verify1 are their own phases (ESTIMATE weights
    until a real round reruns the fit): a single-kind verify1 wave is billed
    to verify1 exactly, a mixed email1 + identify wave splits by the
    weights, and both carry their subagent names."""
    cc = load(None)
    A = 'bc-cccc3333'
    ev = lambda t, usd: [ms(t), 'grok-4.7', 'INCLUDED', 1_000_000, 900_000, 10_000, usd * 100, A, 1]
    job = lambda n, kind: {'n': n, 'subagent': f'batch-{kind}', 'kind': kind, 'prompts': ['p.md']}
    rs = {'waves': [{'at': '2026-10-26T10:00:00Z', 'jobs': [job(1, 'email1'), job(2, 'identify')]},
                    {'at': '2026-10-26T11:00:00Z', 'jobs': [job(1, 'verify1')]}]}
    events = [ev('2026-10-26T09:59:00Z', 1.0), ev('2026-10-26T10:00:10Z', 3.0), ev('2026-10-26T10:00:11Z', 2.0),
              ev('2026-10-26T11:00:10Z', 2.5)]
    c = cc.cost(events, rs, A)
    w = cc.KIND_WEIGHT
    check('email1 and verify1 are phases', ('email1' in cc.PHASES, 'verify1' in cc.PHASES), (True, True))
    check('a mixed email1 + identify wave splits by the weights',
          (round(c['phase']['email1'], 4), round(c['phase']['identify'], 4)),
          (round(5.0 * w['email1'] / (w['email1'] + w['identify']), 4),
           round(5.0 * w['identify'] / (w['email1'] + w['identify']), 4)))
    check('a verify1 wave is billed to verify1 exactly', round(c['phase']['verify1'], 2), 2.5)
    check('the round agent keeps the rest', round(c['phase']['agent'], 2), 1.0)
    check('named by their subagents', (cc.PHASE_NAME['email1'], cc.PHASE_NAME['verify1']),
          ('email1-writer', 'email1-verifier'))
    check('openers stay only as a retired phase', cc.PHASE_NAME['openers'], 'openers (retired 2026-10-26)')


def test_real_oct19a():
    """The research doc's oct19a row: bc-e3ab64fb, $100.0, 28 jobs, 142 pushed, $0.70."""
    ev_path = os.environ.get('CURSOR_EVENTS')
    if not ev_path or not os.path.exists(ev_path):
        print('skip test_real_oct19a: set CURSOR_EVENTS to an exported usage-events JSON')
        return
    cc = load(None)
    sc = cc.scorecard('oct19a', json.load(open(ev_path)))
    c = sc['cost']
    check('oct19a agent', c['agent'][:11], 'bc-e3ab64fb')
    check('oct19a $ total', round(c['usd'], 1), 100.0)
    check('oct19a jobs billed', (c['jobs_billed'], c['jobs']), (28, 28))
    check('oct19a subagent $', round(c['usd'] - c['phase']['agent'], 1), 91.4)
    check('oct19a pushed, $ per person', (sc['out']['pushed'], round(sc['usd_per_person'], 2)), (142, 0.70))


def main() -> int:
    for t in (test_synthetic, test_email1_verify1_phases, test_real_oct19a):
        t()
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print('all cursor_cost tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
