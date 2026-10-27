"""Offline tests for round_report.py and round_dispatch.py: a fake 2-batch
round in a temp repo root (fake run files, fake shared scripts, fake git),
plus a read-only render over the real cursor-oct13r-b1 files when they exist.
Nothing is approved, sent, committed or written outside the temp dirs.

    python3 context/process/workflows/batch-cursor/test_round_report.py
"""
from __future__ import annotations

import csv
import importlib.util
import io
import json
import glob
import os
import sys
import tempfile
import time
import types
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
W_BATCH = 'context/process/workflows/batch'


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, f'{name}.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rr = load('round_report')
rd = load('round_dispatch')
REAL_SPAWN = rd.spawn          # setup() swaps in FakeScripts.spawn

FAILURES: list[str] = []


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


def has(label, text, needle):
    if needle not in text:
        FAILURES.append(f'{label}: {needle!r} not in output')


D, T, L = '2026-10-06', '2026-10-13', 'tst-r1'
RUNS = 'tools/planner/runs'


# ------------------------------------------------------------------ fixture

def w(root, rel, obj):
    full = os.path.join(root, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, 'w') as f:
        f.write(obj if isinstance(obj, str) else json.dumps(obj))
    return rel


def pid(b, i):
    return f'{b}-p{i}'


def make_round(root, batches=('b1', 'b2')):
    """Per batch: 3 accounts (2 at 51-250, 1 at 11-50), 2+3+4 people found and
    one bank row stopped, 6 picks (3 rendered emails, 1 content, 1 without an
    email, 1 LinkedIn), a judge hold, a dash and a banned phrase in the copy."""
    cands, find_lines = [], []
    rows_total, bank_stops, row = 0, [], 0
    for b in batches:
        B = f'{L}-{b}'
        accts = [(f'{b}-a{i}', f'acc{i}-{b}.com') for i in range(3)]
        for i, (aid, dom) in enumerate(accts):
            cands.append({'record_id': aid, 'name': f'Acct {i} {b}', 'domain': dom,
                          'employee_range': '51-250' if i < 2 else '11-50'})
            find_lines.append(f'{B} {dom}')
            n = 2 + i
            people = f'tools/finder/runs/{T}-{B}-find-{rr.slug(dom)}-people.csv'
            buf = io.StringIO()
            wr = csv.DictWriter(buf, fieldnames=['full_name', 'persona'])
            wr.writeheader()
            for k in range(n):
                wr.writerow({'full_name': f'x{k}', 'persona': 'C-suite'})
            w(root, people, buf.getvalue())
            # an absolute path from another machine, re-rooted by round_report.local
            w(root, f'tools/finder/runs/{T}-{B}-find-{rr.slug(dom)}.json',
              {'cost': {'total_usd': 0.10}, 'report': {'people_csv': '/workspace/' + people}})
            if i == 0:
                bank_stops.append({'id': f'row:{row}', 'reason': 'write:conflicting_identity'})
            row += n
            rows_total += n
        w(root, f'{RUNS}/{D}-{B}-cohort.txt', ''.join(f'{a}\t{d}\t{d}\n' for a, d in accts))
        plan = f'{RUNS}/{D}-{B}-final-plan.json'
        routing = f'{RUNS}/{D}-{B}-final-routing.json'
        picks = [
            {'record_id': pid(b, 1), 'account_id': accts[0][0], 'name': 'Ann Lee', 'email': f'ann@acc0-{b}.com',
             'verification': 'Verified', 'channel': 'Email', 'lane': 'sales', 'level': 'L4', 'use_case': 'slow-listing',
             'company_domain': accts[0][1], 'campaign_ids': ['c1']},
            {'record_id': pid(b, 2), 'account_id': accts[0][0], 'name': 'B Smith', 'email': f'b@acc0-{b}.com',
             'verification': 'Verified', 'channel': 'Email', 'lane': 'sales', 'level': 'L3', 'use_case': 'slow-listing',
             'company_domain': accts[0][1], 'campaign_ids': ['c1']},
            {'record_id': pid(b, 3), 'account_id': accts[1][0], 'name': 'Cara Diaz', 'email': 'cara@other.com',
             'verification': 'Verified', 'channel': 'Email', 'lane': 'sales', 'level': 'L2', 'use_case': 'slow-listing',
             'company_domain': accts[1][1], 'campaign_ids': ['c1']},
            {'record_id': pid(b, 4), 'account_id': accts[1][0], 'name': 'Dan Wu', 'email': f'dan@acc1-{b}.com',
             'verification': 'Verified', 'channel': 'Email', 'lane': 'content', 'level': 'L1', 'use_case': 'advice',
             'company_domain': accts[1][1], 'campaign_ids': ['c2']},
            {'record_id': pid(b, 5), 'account_id': accts[1][0], 'name': 'Eve Ng', 'email': None, 'channel': 'Email',
             'lane': 'sales', 'level': 'L1', 'use_case': 'intro', 'company_domain': accts[1][1], 'campaign_ids': ['c1']},
            {'record_id': pid(b, 6), 'account_id': accts[0][0], 'name': 'Fay Oz', 'email': None, 'channel': 'LinkedIn',
             'lane': 'podcast', 'level': 'L4', 'use_case': 'guest-invite', 'company_domain': accts[0][1],
             'campaign_ids': ['li1']},
        ]
        w(root, plan, {'cohort_path': f'{RUNS}/{D}-{B}-cohort.txt', 'picks': picks,
                       'accounts': [{'record_id': a, 'name': f'Acct {i} {b}', 'domain': d}
                                    for i, (a, d) in enumerate(accts[:2])]})
        w(root, routing, {'people': [p['record_id'] for p in picks],
                          'person_campaign': {p['record_id']: p['campaign_ids'][0] for p in picks}})
        facts = w(root, f'tools/research/runs/{T}-{B}-listings-facts.json', {'facts': [
            {'account_id': accts[0][0], 'name': 'listing_category', 'value': 'with_days'},
            {'account_id': accts[1][0], 'name': 'listing_category', 'value': 'none'}]})
        hk = f'{T}-{B}-hooks'
        w(root, f'tools/research/runs/{hk}/state.json', {'cost': {'exa_usd': 0.03}, 'people': {
            'gus': {'status': 'stopped', 'person': {'name': 'Gus Hale'},
                    'stop': {'stage': 'judge', 'reason': 'judge:hold',
                             'detail': 'firm outside the ICP: grocery-anchored retail centers only'}},
            pid(b, 6): {'status': 'stamped', 'person': {'name': 'Fay Oz'},
                        'outreach_hook': 'your panel – loved it. Want to come on my podcast?'}}})
        w(root, f'tools/research/runs/{T}-{B}-openers-openers-stamp.json',
          {'report': {'writes': [{'record_id': pid(b, 1), 'outreach_hook': 'The Lenox floor plan is up for rent.'}]}})
        w(root, f'tools/ingest/runs/{T}-{B}-review.json', {'applied': True, 'stages': [{'name': 'review', 'stopped': [
            {'id': pid(b, 4), 'reason': 'review:not_personalized', 'detail': 'c2'},
            {'id': pid(b, 5), 'reason': 'review:no_email', 'detail': pid(b, 5)},
            {'id': pid(b, 6), 'reason': 'review:not_email', 'detail': 'li1'}]}],
            'report': {'review': {'rendered': 3, 'renders': [
                {'record_id': pid(b, 1), 'text': 'Campaign: c1\n\nSubject: hi\n\nHi Ann,\n\nI came across the Lenox '
                                                 '— nice.\n\nBest,\nLuka'},
                {'record_id': pid(b, 2), 'text': 'Campaign: c1\n\nSubject: hi\n\nHi B,\n\nThe Lenox is up.'},
                {'record_id': pid(b, 3), 'text': 'Campaign: c1\n\nSubject: hi\n\nHi Cara,\n\nThe Lenox is up.'}]}}})
        w(root, f'{RUNS}/{T}-{B}-final.json', {'ended': '2026-10-13T12:00:00Z', 'stages': [
            {'name': 'accounts', 'stopped': [{'id': accts[2][0], 'reason': 'accounts:out_of_icp',
                                              'detail': 'icp_status Out - Not PM'}]}]})
        w(root, f'tools/finder/runs/{T}-{B}-c1-contact.json',
          {'started': '2026-10-13T11:00:00Z', 'cost': {'total_usd': 0.05}, 'report': {'outcome_counts': {'found_verified': 3}}})
        w(root, f'tools/finder/runs/{T}-{B}-c2-contact.json',
          {'started': '2026-10-13T12:05:00Z', 'cost': {'total_usd': 0.01}, 'report': {'outcome_counts': {'found_verified': 1}}})
        stages = {'prepare': ('10:00:00', '10:10:00'), 'contact': ('10:30:00', '12:00:00'),
                  'hooks-write': ('12:20:00', '12:21:00'), 'hooks-judge': ('12:40:00', '12:41:00'),
                  'finish': ('13:00:00', '13:02:00')}
        w(root, f'{RUNS}/{D}-{B}-cursor-state.json', {
            'label': L, 'batch': b, 'B': B, 'plan_date': D, 'today': T, 'cohort': f'{RUNS}/{D}-{B}-cohort.txt',
            'final': {'plan': plan, 'routing': routing}, 'facts': ['/workspace/' + facts], 'next': None,
            'push_main': True, 'no_push': False,
            'writes': {'hooks': {'run_id': hk}},
            'contact': {'rounds': 2, 'spend': 0.06, 'found': 4},
            'stages': {k: {'status': 'done', 'started': f'{T}T{a}Z', 'ended': f'{T}T{e}Z'} for k, (a, e) in stages.items()}})
    w(root, f'{RUNS}/{D}-{L}-candidates.json', {'refill_accounts': cands})
    w(root, f'{RUNS}/{D}-{L}-find.txt', '\n'.join(find_lines) + '\n')
    w(root, f'tools/ingest/runs/{T}-{L}-bank.json', {'applied': True, 'stages': [
        {'name': 'clean', 'arrived': rows_total, 'stopped': []},
        {'name': 'write', 'arrived': rows_total, 'stopped': bank_stops},
        {'name': 'queue', 'arrived': rows_total, 'stopped': [{'id': f'row:{i}'} for i in range(rows_total)]}]})
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=['record_id', 'company_domain', 'icp_verdict', 'icp_evidence'])
    wr.writeheader()
    wr.writerow({'record_id': 'b1-a1', 'company_domain': 'acc1-b1.com', 'icp_verdict': 'unclear',
                 'icp_evidence': 'office and multifamily'})
    wr.writerow({'record_id': 'zz', 'company_domain': 'other.com', 'icp_verdict': 'out_commercial'})
    w(root, f'tools/finder/runs/{T}-{L}-precheck-identity.csv', buf.getvalue())
    # round.py's shape: each step stamped `at` when it ends, plus the commit
    w(root, f'{RUNS}/{D}-{L}-round-prepare.json', {'status': 'done', 'started': f'{T}T09:00:00Z',
                                                    'ended': f'{T}T09:46:00Z', 'steps': {
        'check': {'status': 'done', 'at': f'{T}T09:01:00Z'}, 'sweep': {'status': 'done', 'at': f'{T}T09:02:00Z'},
        'pick': {'status': 'done', 'at': f'{T}T09:05:00Z'}, 'find': {'status': 'done', 'at': f'{T}T09:25:00Z'},
        'bank': {'status': 'done', 'at': f'{T}T09:45:00Z'}, 'commit': {'result': 'committed', 'at': f'{T}T09:46:00Z'}}})
    return {'label': L, 'batches': list(batches), 'linkedin_batch': 'b1', 'plan_date': D, 'today': T,
            'plan_today': T, 'created': f'{T}T08:59:00Z',
            'state_paths': {b: f'{RUNS}/{D}-{L}-{b}-cursor-state.json' for b in batches},
            'prepare_path': f'{RUNS}/{D}-{L}-round-prepare.json',
            'runs': {b: {'stage': 'finish', 'failed': False} for b in batches},
            'prompt_attempts': {'tools/research/runs/x/prompts/openers-01.md': 2},
            'gave_up': [], 'waves': [{'at': f'{T}T10:12:00Z', 'jobs': ['a', 'b']}],
            'report': {'status': 'pending', 'path': None}, 'approval': None, 'dispatch': {}, 'writeback': None}


# ------------------------------------------------------------------ round_report

def test_report_fake_round():
    with tempfile.TemporaryDirectory() as root:
        rs = make_round(root)
        path = rr.draft(rs, root)
        check('report path', path, f'{RUNS}/{D}-{L}-round-report.md')
        text = open(os.path.join(root, path)).read()
        has('system header', text, f'# Round {L}: Cursor round v3 (Grok 4.7)')
        # accounts: 3 per batch, so missed with the split
        has('accounts bar', text, '| missed | 3 accounts (2 at 51-250, 1 at 11-50) |')
        # banked: b1 rows 0-8 (row 0 stopped) -> 8 of 9; b2 rows 9-17 (row 9 stopped) -> 8 of 9
        has('banked from the one bank', text, '8 banked of 9 found')
        has('picks bar', text, '| Picks in the final plan ≥ 48 | missed | 6 |')
        has('verified incl. post-freeze find', text, '5 (4 in the frozen plan + 1 verified by the last lookup round')
        has('rendered', text, '| missed | 3; 1 stopped review:no_email |')
        # spend: finder 3 x 0.10 + lookups 0.06 + hooks Exa 0.03
        has('spend', text, '$0.39 (finder $0.30 · lookups $0.06 · presence $0.00 · hooks Exa $0.03)')
        has('linkedin bar on b1', text, '| LinkedIn picks 4-12 (LinkedIn batch only) | missed | 1 |')
        has('linkedin n/a on b2', text, 'n/a · not the LinkedIn batch (1)')
        has('stage minutes', text, '| contact | done | 90.0 |')
        has('waits between stages', text, 'prepare → contact 20.0')
        has('round wall clock from prepare start', text, '| Round wall clock (prepare start to last batch in review) '
                                                         '| 4 h 02 m |')
        has('prepare steps', text, '| find | done | 20.0 |')
        has('retried prompts', text, 'Prompts re-issued: 1.')
        has('holds: review stop', text, '| Eve Ng | review:no_email |')
        has('holds: judge', text, '| Gus Hale | judge:hold | firm outside the ICP')
        has('holds: planner account stop', text, '| Acct 2 b1 | accounts:out_of_icp | icp_status Out - Not PM |')
        has('group table', text, '| 1 · Listing with days | 1: Acct 0 b1 |')
        has('group none', text, '| 3 · No listing of their own | 1: Acct 1 b1 |')
        has('not researched', text, '| Not researched | 1: Acct 2 b1 |')
        has('plan table', text, '| L4 | sales | slow-listing | 1 |')
        has('linkedin row', text, '| L4 | podcast (LinkedIn) | guest-invite | 1 |')
        has('lane totals', text, 'Lane totals: sales 4, podcast 1, mentorship 0, content 1. Channel: Email 5, LinkedIn 1.')
        has('checks section', text, '## Output checks (agent fills this in)')
        has('checks leave fixes to Luka in Attio', text, 'Luka fixes or holds it in Attio at review')
        check('checks never tell the agent to fix or hold a pick', 'fix it or hold the pick' in text, False)
        has('greeting candidate', text, "| B Smith | 'B' | rendered |")
        has('domain mismatch', text, '| Cara Diaz | other.com | acc1-b1.com | Luka decides |')
        has('icp: pre-check', text, '| Acct 1 b1 | pre-check unclear | office and multifamily | Luka decides |')
        has('icp: judge', text, '| Gus Hale | judge:hold |')
        has('copy: em dash in a render', text, '| em dash |')
        has('copy: banned phrase', text, '| "came across" |')
        has('copy: en dash in an unrendered LinkedIn hook', text, '| en dash | your panel')
        check('pre-check row of another round account ignored', 'other.com | pre-check' in text, False)
        check('content and LinkedIn are not holds', '| Dan Wu |' in text, False)
        # no exa-calls-*.jsonl file was ever written for this fake round
        has('no exa log: round total says not logged', text,
            f'Subagent Exa (listing research, identify, opener checks) | not logged (exa_cli.py logging started '
            f'{rr.EXA_LOGGING_STARTED}) |')
        has('no exa log: per-batch sentence says not logged', text,
            f'Listing research Exa calls from subagents: not logged (exa_cli.py logging started '
            f'{rr.EXA_LOGGING_STARTED}).')
        has('hook x magnet section before listing groups', text, '### Hook x magnet (round)')
        check('hook x magnet comes before listing groups', text.index('### Hook x magnet (round)')
              < text.index('### Listing groups (round)'), True)
        has('config line, no preflight read this fixture', text, 'Config: outreach copy unknown version (not checked)')
        has('H2 not Live with no preflight', text, 'H2 (hiring): not Live.')
        if rr.email1_tables_mod() is None:
            has('check 7 degrades gracefully with no email1_tables.py yet', text,
                'email1_tables.py is not built yet')
        else:
            has('no email1 run in this fixture: said so, never a crash', text,
                'No email1 run for any batch this round.')


FRAME = 'Hi {{first_name}},\n\n{{hook}} I can send you a one-page plan to lease it faster.\n\nBest,\nLuka'
MAGNET_LINE = 'I can send you a one-page plan to lease it faster.'


def e1_row(rid, hook, magnet, level, line, *, stop=None, subject='leasing at Acme', company='Acme',
           listing_days=None, found_at='2026-10-13', listing_name='The Lenox', account_id='b1-a0',
           window=(30, 90), detail=''):
    """One email1 state.json person row (CONTEXT SS3.8), as W3's prepare and
    verify-ingest leave it. `stop` (a reason code): held before review;
    `window`: the hook criteria prepare copied into the row."""
    status = 'stopped' if stop else 'verified'
    facts = {}
    if listing_days is not None:
        facts = {'listing_category': {'name': 'listing_category', 'value': 'with_days', 'found_at': found_at},
                 'listing_name': {'name': 'listing_name', 'value': listing_name, 'found_at': found_at},
                 'listing_days': {'name': 'listing_days', 'value': str(listing_days), 'found_at': found_at}}
    return {'record_id': rid, 'account_id': account_id, 'level': level, 'hook_id': hook, 'magnet_id': magnet,
            'status': status, 'subject_1': subject, 'company_short': company, 'frame': FRAME,
            'magnet_line': MAGNET_LINE, 'email_1': FRAME.replace('{{hook}}', line), 'listing_name': listing_name,
            'hook': {'name': hook, 'signal': 'listing' if listing_days is not None else 'none',
                     'criteria': {'listing_days': list(window)} if listing_days is not None else {}},
            'facts': facts, 'stop': {'reason': stop, 'detail': detail} if stop else None}


def email1_state(root, B, people, T_=None):
    return w(root, f'tools/research/runs/{T_ or T}-{B}-email1/state.json', {'batch': B, 'people': people})


class FakeET:
    """email1_tables.py's settled API (origin/sm/W2-w2), signature for
    signature: load_rows(root, batch) -> (run_id, people), rule_hits(people)
    -> dict, pair_table(people) -> str, person_table(people) -> str. Reads
    the same state.json files the real module does."""
    seen_roots: list = []

    @staticmethod
    def load_rows(root, batch):
        FakeET.seen_roots.append(root)
        names = sorted(n for n in os.listdir(root) if n.endswith(f'-{batch}-email1'))
        if not names:
            return None, {}
        return names[-1], json.load(open(os.path.join(root, names[-1], 'state.json')))['people']

    @staticmethod
    def rule_hits(people):
        v = [r for r in people.values() if r.get('status') == 'verified']
        return {'people': len(v), 'stopped': len(people) - len(v), 'findings': {'em_dash': 1},
                'flags': {'email1:same_shape': 2}, 'magnet_altered': 1, 'subject_mismatch': 1}

    @staticmethod
    def pair_table(people):
        return '| Hook | Magnet | L4 | L3 | L2 | L1 | Total |\n|---|---|---|---|---|---|---|\n' + \
               f'| H1 | 24 | {len(people)} | 0 | 0 | 0 | {len(people)} |\n\nHeld before review: 0 (none)'

    @staticmethod
    def person_table(people):
        return '| Record | Campaign | Pair | Subject |\n|---|---|---|---|\n' + \
               '\n'.join(f'| {rid} |  |  | {r.get("subject_1")} |' for rid, r in sorted(people.items()))


def hook_magnet_round(root):
    rs = make_round(root)
    L_ = rs['label']
    w(root, f'{RUNS}/{rs["plan_date"]}-{L_}-preflight.json',
      {'at': '2026-10-26T12:00:00Z',
       'outreach_copy': {'status': 'fresh', 'version': 'oc-test-9', 'live_hooks': [
           {'id': 'H1', 'signal': 'listing'}, {'id': 'H2', 'signal': 'hiring'}]}})
    w(root, f'tools/research/runs/2026-10-13-{L_}-hiring-facts.json', {'facts': []})
    for b in ('b1', 'b2'):
        email1_state(root, f'{L_}-{b}', {
            f'{b}-p1': e1_row(f'{b}-p1', 'H1', '24', 'L4', 'The Lenox has been listed 40 days.', listing_days=40),
            f'{b}-p2': e1_row(f'{b}-p2', 'H1', '24', 'L3', 'The Lenox has been listed 40 days.', listing_days=40,
                              stop='verify1:hold')})
    return rs


def test_hook_magnet_section_with_live_h2_and_a_fake_email1_tables():
    """ORC-CUR check 7 / Config line / H2 row through a fake that mirrors
    W2's email1_tables API exactly (load_rows(root, batch) -> (run_id,
    people) and the rest take the people dict), so a signature drift fails
    here instead of hiding behind 'No email1 run'."""
    with tempfile.TemporaryDirectory() as root:
        rs = hook_magnet_round(root)
        real = rr.email1_tables_mod
        rr.email1_tables_mod = lambda: FakeET()
        FakeET.seen_roots = []
        try:
            text = open(os.path.join(root, rr.draft(rs, root))).read()
        finally:
            rr.email1_tables_mod = real
        has('config line shows the real version and status', text, 'Config: outreach copy oc-test-9 (fresh), '
            '2 live hook(s).')
        has('H2 row says Live and that hiring.py ran', text, 'H2 (hiring): Live, hiring.py ran this round.')
        check('load_rows got the runs dir under the round root, once per batch', FakeET.seen_roots,
              [os.path.join(root, 'tools/research/runs')] * 2)
        has('both batches\' runs named', text, f'{L}-b2 `{T}-{L}-b2-email1` (2 people)')
        check('never the no-run line', 'No email1 run' in text, False)
        has('the pair table header (F12.4)', text, '| Hook | Magnet | L4 | L3 | L2 | L1 | Total |')
        has('one people dict across the round', text, '| H1 | 24 | 4 | 0 | 0 | 0 | 4 |')
        has('the person table', text, '| b2-p2 |  |  | leasing at Acme |')
        has('check 7 from rule_hits', text, 'Email 1 rules: 5 hits (check 7 = 5; 2 verified email(s), 2 held before '
            'review); findings em_dash 1; flags email1:same_shape 2; magnet_altered 1; subject_mismatch 1')
        check('the section sits before the listing groups', text.index('Email 1 rules:')
              < text.index('### Listing groups (round)'), True)


def test_hook_magnet_section_with_the_real_email1_tables_when_present():
    """W2's real email1_tables.py, once it sits beside batch-cursor (after
    the merge; before it, nothing to test): its check_email1 import is
    replaced by a clean fake (W2's own test does the same), so the report
    must show the real pair table and 'Email 1 rules: 0 hits'."""
    et = rr.email1_tables_mod()
    if et is None:
        return
    if hasattr(et, '_check_email1'):
        et._check_email1 = lambda: (lambda line, row: (line, [], []))
    with tempfile.TemporaryDirectory() as root:
        rs = hook_magnet_round(root)
        real = rr.email1_tables_mod
        rr.email1_tables_mod = lambda: et
        try:
            text = open(os.path.join(root, rr.draft(rs, root))).read()
        finally:
            rr.email1_tables_mod = real
        check('real module: never the no-run line', 'No email1 run' in text, False)
        has('real module: pair table', text, '| H1 | 24 | 2 | 0 | 0 | 0 | 2 |')
        has('real module: held before review', text, 'Held before review: 2 (verify1:hold 2)')
        has('real module: check 7 clean', text, 'Email 1 rules: 0 hits (check 7 = 0; 2 verified email(s)')


# ------------------------------------------------------------------ F9.6: auto-reject follows the pair

def write_config(root, h91='listing_days: 30-90', m90=''):
    """A real exported config (tools.ingest.outreach_copy.dumps of the
    builder's phase-1 TEST sheet) at the round root, with H91's (and
    optionally magnet 90's) listing_days window set."""
    if REPO not in sys.path:
        sys.path.insert(0, REPO)
    from tools.ingest import outreach_copy as oc
    from tools.ingest.fixtures.outreach_copy import builder
    sb = builder.test_set_stage_1_2()
    for e in sb._hooks:
        if e[0] == 'row' and e[2][0] == 'H91':
            e[2][7] = h91
    for e in sb._magnets:
        if e[0] == 'row' and e[2][0] == '90':
            e[2][10] = m90
    cfg, problems = oc.build(sb.raw(), '2026-10-26T00:00:00Z')
    if cfg is None:
        raise AssertionError(f'fixture config did not build: {[p.code for p in problems]}')
    return w(root, rr.OUTREACH_COPY_YAML, oc.dumps(cfg))


def f96_round(root, days, *, cat='with_days', gone_later=False, row_window=(30, 90), config=True, m90='',
              extra_e1=None):
    """b1: p1 (account b1-a0) has a verified H91 x 90 listing-hook email 1,
    rendered into review; b1-a0's listing research says `days` (found on
    AS_OF). p3 (account b1-a1, listing 75 days) has an opener only, with no
    listing-hook email. The batch's old openers stamp is replaced by p3's."""
    rs = make_round(root)
    B1 = f'{L}-b1'
    facts = [{'account_id': 'b1-a0', 'name': 'listing_category', 'value': cat, 'found_at': '2026-10-13'},
             {'account_id': 'b1-a0', 'name': 'listing_name', 'value': 'The Lenox', 'found_at': '2026-10-13'},
             {'account_id': 'b1-a0', 'name': 'listing_days', 'value': str(days), 'found_at': '2026-10-13'},
             {'account_id': 'b1-a1', 'name': 'listing_category', 'value': 'with_days', 'found_at': '2026-10-13'},
             {'account_id': 'b1-a1', 'name': 'listing_days', 'value': '75', 'found_at': '2026-10-13'}]
    if gone_later:
        facts.append({'account_id': 'b1-a0', 'name': 'listing_category', 'value': 'none', 'found_at': '2026-10-13'})
    w(root, f'tools/research/runs/{T}-{B1}-listings-facts.json', {'facts': facts})
    w(root, f'tools/research/runs/{T}-{B1}-openers-openers-stamp.json',
      {'report': {'writes': [{'record_id': pid('b1', 3), 'outreach_hook': 'The Elm unit is up for rent.'}]}})
    people = {pid('b1', 1): e1_row(pid('b1', 1), 'H91', '90', 'L4', 'The Lenox has been up a while.',
                                   listing_days=days, window=row_window)}
    people.update(extra_e1 or {})
    email1_state(root, B1, people)
    if config:
        write_config(root, m90=m90)
    return rs


def listing_hits(rs, root):
    return sorted((h['record_id'], h['rule'], h['draft']) for h in rr.rule_breakers(rs, root, AS_OF)
                  if h['rule'] in ('listing_window', 'listing_gone', 'listing_70'))


def test_f96_listing_hook_follows_its_pairs_window():
    p1, p3 = pid('b1', 1), pid('b1', 3)
    with tempfile.TemporaryDirectory() as root:
        rs = f96_round(root, 75)
        check('75 days under a 30-90 window: not a hit; the opener at 75 still is, at 70',
              listing_hits(rs, root), [(p3, 'listing_70', True)])
    with tempfile.TemporaryDirectory() as root:
        rs = f96_round(root, 95)
        check('95 days under a 30-90 window: a hit on the draft', listing_hits(rs, root),
              [(p1, 'listing_window', True), (p3, 'listing_70', True)])
        top = rr.text(rs, root, AS_OF).split('## Headline')[0]
        has('the hold block names the pair, the window and the age', top,
            "listing past its pair's listing_days max | listing facts: H91 x 90 window 30-90: listing_days 95 on "
            "2026-10-13, so 95 days by 2026-10-13")
    with tempfile.TemporaryDirectory() as root:
        rs = f96_round(root, 60, gone_later=True)
        check('the listing is gone (the newest research says none): a hit', listing_hits(rs, root),
              [(p1, 'listing_gone', True), (p3, 'listing_70', True)])


def test_f96_window_comes_from_the_sheet_config():
    p1, p3 = pid('b1', 1), pid('b1', 3)
    with tempfile.TemporaryDirectory() as root:
        rs = f96_round(root, 75, row_window=(30, 60))
        check('the config says 30-90, the row\'s prepare-time copy 30-60: the config wins, no hit',
              listing_hits(rs, root), [(p3, 'listing_70', True)])
    with tempfile.TemporaryDirectory() as root:
        rs = f96_round(root, 75, row_window=(30, 60), config=False)
        check('no exported config: the row\'s own criteria stand in (75 > 60)', listing_hits(rs, root),
              [(p1, 'listing_window', True), (p3, 'listing_70', True)])
    with tempfile.TemporaryDirectory() as root:
        rs = f96_round(root, 85, m90='listing_days: 30-80')
        check('the magnet narrows the pair: H91 30-90 x magnet 90 30-80, 85 is a hit', listing_hits(rs, root),
              [(p1, 'listing_window', True), (p3, 'listing_70', True)])
        has('the narrowed window is named', rr.text(rs, root, AS_OF), 'H91 x 90 window 30-80')


def test_f96_email1_holds_are_read_and_never_the_70_day_rule():
    p2 = pid('b1', 2)
    held = {p2: e1_row(p2, 'H91', '90', 'L3', '', listing_days=40, stop='email1:held_by_writer',
                       detail='listing gone: the Lenox is off their site')}
    with tempfile.TemporaryDirectory() as root:
        rs = f96_round(root, 40, extra_e1=held)
        hits = sorted((h['record_id'], h['rule'], h['draft']) for h in rr.rule_breakers(rs, root, AS_OF)
                      if h['record_id'] == p2)
        check('an email1 writer hold naming a gone listing is a listing_gone hit for that person', hits,
              [(p2, 'listing_gone', True)])
    held = {p2: e1_row(p2, 'H91', '90', 'L3', '', listing_days=40, stop='verify1:hold',
                       detail='listing up 80 days: reads stale')}
    with tempfile.TemporaryDirectory() as root:
        rs = f96_round(root, 40, extra_e1=held)
        check('a verifier hold that mentions 80 days is never the 70-day opener rule',
              [h for h in rr.rule_breakers(rs, root, AS_OF) if h['record_id'] == p2], [])


def test_subagent_exa_spend():
    """exa_cli.py's per-call log, summed by round_report.subagent_exa: only
    lines inside the round's window count, malformed lines are ignored, and
    a BATCH_LABEL tag attributes a line to its batch -- untagged lines stay
    at round level only."""
    with tempfile.TemporaryDirectory() as root:
        rs = make_round(root)          # created: 2026-10-13T08:59:00Z
        day1 = f'tools/research/runs/exa-calls-{T}.jsonl'          # 2026-10-13
        day2 = 'tools/research/runs/exa-calls-2026-10-14.jsonl'    # a preview's window runs to "now"
        w(root, day1, '\n'.join([
            json.dumps({'ts': f'{T}T10:00:00Z', 'kind': 'search', 'query': 'q1', 'num_results': 5, 'results': 2,
                        'costDollars': {'total': 0.5}, 'tags': {'BATCH_LABEL': f'{L}-b1'}}),
            # before the round was created -- a leftover call from an earlier round, must not be counted
            json.dumps({'ts': f'{T}T00:00:00Z', 'kind': 'search', 'query': 'old', 'num_results': 5, 'results': 0,
                        'costDollars': {'total': 100.0}}),
            'not even json',
            json.dumps(['also not a dict']),
            # inside the window, no costDollars at all -- counts as a call, adds no cost
            json.dumps({'ts': f'{T}T10:05:00Z', 'kind': 'fetch', 'urls': 'http://x', 'num_results': 1, 'results': 0,
                        'costDollars': None}),
        ]) + '\n')
        w(root, day2, json.dumps({'ts': '2026-10-14T01:00:00Z', 'kind': 'search', 'query': 'q2', 'num_results': 5,
                                  'results': 1, 'costDollars': {'total': 0.2}}) + '\n')
        se = rr.subagent_exa(rs, root)
        check('logged', se['logged'], True)
        check('total excludes the stale and malformed lines', round(se['total'], 2), 0.70)
        check('calls counted (malformed and out-of-window skipped)', se['calls'], 3)
        check('by_tag attributes only the tagged line', se['by_tag'], {f'{L}-b1': {'total': 0.5, 'calls': 1}})

        # the drafted report ends the window with the round (last batch in
        # review 13:02 on the 13th), so the 10-14 call is not this round's
        text = rr.text(rs, root)
        has('round total row', text, 'Subagent Exa (listing research, identify, opener checks) | $0.50 (2 calls) |')
        has('b1 sentence uses its own tagged total', text,
            'Listing research Exa calls from subagents: $0.50 (1 call).')
        has('b2 sentence falls back to round level (untagged)', text,
            'Listing research Exa calls from subagents: $0.50 (2 calls) at round level only '
            '(not tagged per batch).')


def test_subagent_exa_per_round_file_and_jobs():
    """2026-10-23: exa_cli on a round VM writes <D>-<L>-exa-calls.jsonl;
    it is read alongside the daily files and split by `job`."""
    with tempfile.TemporaryDirectory() as root:
        rs = make_round(root)
        per_round = f"tools/research/runs/{rs['plan_date']}-{L}-exa-calls.jsonl"
        w(root, per_round, '\n'.join([
            json.dumps({'ts': f'{T}T10:00:00Z', 'kind': 'search', 'job': 'identify', 'num_results': 3,
                        'results': 3, 'costDollars': {'total': 0.007}, 'tags': {'ROUND_LABEL': L}}),
            json.dumps({'ts': f'{T}T10:01:00Z', 'kind': 'search', 'job': 'identify', 'cached': True,
                        'num_results': 3, 'results': 3, 'costDollars': {'total': 0.0}, 'tags': {'ROUND_LABEL': L}}),
            json.dumps({'ts': f'{T}T10:02:00Z', 'kind': 'fetch', 'job': 'listings', 'num_results': 1,
                        'results': 1, 'costDollars': {'total': 0.001}, 'tags': {'ROUND_LABEL': L}}),
        ]) + '\n')
        se = rr.subagent_exa(rs, root)
        check('per-round file logged', se['logged'], True)
        check('per-round calls', se['calls'], 3)
        check('per-round total', round(se['total'], 3), 0.008)
        check('by_job', {k: (round(v['total'], 3), v['calls']) for k, v in se['by_job'].items()},
              {'identify': (0.007, 2), 'listings': (0.001, 1)})


def test_exa_window_ends_with_the_round():
    """A re-draft the next day, or another round's calls the same day,
    never count: the window ends at the last batch in review, and a line
    tagged for another round is skipped even inside it."""
    with tempfile.TemporaryDirectory() as root:
        rs = make_round(root)          # created 08:59, last batch in review 13:02 on the 13th
        line = lambda t, usd, **tags: json.dumps({'ts': f'{T}T{t}Z', 'kind': 'search',  # noqa: E731
                                                  'costDollars': {'total': usd},
                                                  **({'tags': tags} if tags else {})})
        w(root, f'tools/research/runs/exa-calls-{T}.jsonl', '\n'.join([
            line('10:00:00', 0.5),                                     # untagged, inside: counted
            line('11:00:00', 0.25, ROUND_LABEL=L),                     # this round: counted
            line('11:30:00', 4.0, ROUND_LABEL='other-r2'),             # another round: skipped
            line('11:40:00', 3.0, BATCH_LABEL='other-r2-b1'),          # another round's batch: skipped
            line('12:00:00', 0.125, BATCH_LABEL=f'{L}-b2'),            # this round's batch: counted
            line('15:00:00', 9.0),                                     # after the round ended: skipped
        ]) + '\n')
        end = rr.ts(f'{T}T13:02:00Z')
        se = rr.subagent_exa(rs, root, end)
        check('only this round, inside its window', (se['total'], se['calls']), (0.875, 3))
        check('a preview (no end) still runs to now', rr.subagent_exa(rs, root)['calls'], 4)
        text = rr.text(rs, root)
        has('the drafted report uses the round\'s end', text,
            'Subagent Exa (listing research, identify, opener checks) | $0.88 (3 calls) |')
        before = rr.text(rs, root)
        w(root, 'tools/research/runs/exa-calls-2026-10-15.jsonl',
          json.dumps({'ts': '2026-10-15T09:00:00Z', 'kind': 'search', 'costDollars': {'total': 7.0}}) + '\n')
        check('a re-draft a day later says the same', rr.text(rs, root), before)


def test_prepull_bill_counted_once_at_round_level():
    """Batched people search (`tools.finder prepull`, label <L>-prepull)
    carries its whole Apify bill on its own report; the round adds it once.
    Its -pulls.json cache and another round's prepull never count."""
    with tempfile.TemporaryDirectory() as root:
        rs = make_round(root)
        w(root, f'tools/finder/runs/{T}-{L}-prepull.json', {'cost': {'total_usd': 0.25, 'billed_usd': 0.25}})
        w(root, f'tools/finder/runs/{T}-{L}-prepull-pulls.json', {'cost': {'total_usd': 99.0}})
        w(root, f'tools/finder/runs/{T}-other-r2-prepull.json', {'cost': {'total_usd': 50.0}})
        check('only this round\'s prepull report', rr.prepull_reports(root, L),
              [f'tools/finder/runs/{T}-{L}-prepull.json'])
        text = rr.text(rs, root)
        # batches: 2 x (finder 0.30 + lookups 0.06 + hooks Exa 0.03) = 0.78, + prepull 0.25
        has('vendor spend includes the batched search once', text,
            '| Vendor spend | $1.03 (pre-check $0.0000, batched people search $0.25, subagent Exa not logged included) |')
    with tempfile.TemporaryDirectory() as root:
        rs = make_round(root)
        check('no prepull report: the line is as before', 'batched people search' in rr.text(rs, root), False)


def test_exa_log_dates_no_created_is_empty():
    """A round state with no 'created' (the real-file read-only test's
    minimal rs) must not crash -- subagent_exa reports not-logged rather
    than guessing a window."""
    se = rr.subagent_exa({}, '/nonexistent')
    check('no created -> not logged', se, {'total': 0.0, 'calls': 0, 'by_tag': {}, 'by_job': {}, 'logged': False})


def test_prepare_rerun_minutes():
    """A rerun on a new VM overwrote the prepare's start: older steps show no
    minutes, and the round clock starts at the round's creation."""
    with tempfile.TemporaryDirectory() as root:
        rs = make_round(root)
        w(root, rs['prepare_path'], {'status': 'done', 'started': f'{T}T09:30:00Z', 'steps': {
            'check': {'status': 'done', 'at': f'{T}T09:31:00Z'}, 'pick': {'status': 'done', 'at': f'{T}T09:05:00Z'},
            'bank': {'status': 'done', 'at': f'{T}T09:50:00Z'}}})
        rows, _ = rr.prepare_steps(rs, root)
        check('rerun step minutes', [(n, m) for n, _, m, _ in rows], [('check', 1.0), ('pick', None), ('bank', 19.0)])
        has('clock from the round creation', rr.text(rs, root),
            '| Round wall clock (prepare start to last batch in review) | 4 h 03 m |')


def test_bank_rows_not_attributable():
    with tempfile.TemporaryDirectory() as root:
        rs = make_round(root)
        w(root, f'tools/ingest/runs/{T}-{L}-bank.json', {'applied': True, 'stages': [{'name': 'clean', 'arrived': 99}]})
        bank = rr.bank_rows(rs, root)
        check('no per-batch numbers on a row mismatch', bank['by_batch'], {})
        has('mismatch is named', bank['note'], 'finder rows 18 != bank rows 99')
        text = rr.text(rs, root)
        has('banked bar n/a with the reason', text, '| n/a | not attributable per batch: finder rows 18')


def test_real_b1_read_only():
    """The real 10-13 cursor-oct13r-b1 files render without writing anything."""
    state = f'{RUNS}/2026-10-06-cursor-oct13r-b1-cursor-state.json'
    if not os.path.exists(os.path.join(REPO, state)):
        print('  (real cursor-oct13r-b1 files not present: skipped)')
        return
    rs = {'label': 'cursor-oct13r', 'batches': ['b1'], 'linkedin_batch': None, 'plan_date': '2026-10-06',
          'today': '2026-10-13', 'plan_today': '2026-10-13', 'state_paths': {'b1': state},
          'runs': {}, 'prompt_attempts': {}, 'gave_up': [], 'waves': [], 'dispatch': {}}
    out = os.path.join(REPO, RUNS, '2026-10-06-cursor-oct13r-round-report.md')
    existed = os.path.exists(out)
    text = rr.text(rs, REPO)
    check('text() writes no report', os.path.exists(out), existed)
    has('real: picks', text, '| Picks in the final plan ≥ 48 | missed | 10 |')
    has('real: banked from the bank report', text, '100 banked of 101 found')
    has('real: one-letter first name found', text, "| B Redden | 'B' | review:missing_variable |")
    has('real: domain mismatch found', text, '| Justin Seger | hillsinc.com | hillsproperties.com | Luka decides |')
    has('real: writer hold', text, 'openers:held_by_writer')
    has('real: rendered', text, '| missed | 4; 0 stopped review:no_email |')
    has('real: spend', text, 'finder $1.37')
    has('real: group table', text, '| 2 · Listing, no days | 9:')


# ------------------------------------------------------------------ round_dispatch

class FakeScripts:
    """approve_drafts.py, dispatch.sh (dry and apply) and writeback.py, as
    files written into the temp root. `bad` = batches whose dry run shows a
    surprise hold; `no_apply_report` = batches whose dispatch writes nothing."""

    def __init__(self, root, bad=(), no_apply_report=(), enrolled=(), sync_fails=False):
        self.root, self.bad, self.no_apply_report = root, set(bad), set(no_apply_report)
        self.sync_fails = sync_fails      # batch_log.py sync raising must never change a dispatch
        self.enrolled = set(enrolled)     # batches a lost run already pushed p1 and p2 of
        self.calls: list[tuple[list[str], dict]] = []
        self.seq: list[str] = []          # scripts and commits in one order (Env writes the commits)
        self.approved: set[str] = set()
        self.n = 0

    def report(self, B, *, applied, dry):
        b = B.rsplit('-', 1)[1]
        approved = B in self.approved
        stopped = [{'id': 'other', 'reason': 'dispatch:not_in_batch'}]
        pre = []
        push = [{'id': pid(b, i), 'reason': 'push:review_pending'} for i in (1, 2, 3)] if not approved else []
        if approved and B.endswith(tuple(self.enrolled)):
            push = [{'id': pid(b, i), 'reason': 'push:already_enrolled'} for i in (1, 2)]
        if B.endswith(tuple(self.bad)):
            pre.append({'id': pid(b, 1), 'reason': 'preflight:in_campaign'})
        passed = (3 if approved else 0) + 1 - len(pre) - (len(push) if approved else 0)
        self.n += 1
        suffix = '-dispatch-dry-check' if dry else '-dispatch'
        path = f'tools/ingest/runs/{T}-{B}{suffix}' + (f'-{self.n}' if self.n > 1 else '') + '.json'
        # 'started' matters now: report.newest/all (round_dispatch's lookup,
        # replacing glob+mtime) filter by it whenever a caller passes
        # `since`, exactly like a real report.build_report always sets.
        w(self.root, path, {'applied': applied, 'balanced': True, 'started': rd.now(), 'ended': f'{T}T15:00:00Z',
                            'stages': [
            {'name': 'dispatch', 'stopped': stopped}, {'name': 'preflight', 'stopped': pre},
            {'name': 'push', 'passed': passed, 'stopped': push}],
            'report': {'provider': 'smartlead', 'pushed': passed if applied else 0, 'routed': passed,
                       'picks_not_in_queue': [pid(b, 5), pid(b, 6)], 'needs_activation': [],
                       'preflight': {'campaigns': {'c1': {'name': 'sales', 'status': 'active'},
                                                   'c2': {'name': 'content', 'status': 'active'},
                                                   'li1': {'name': 'li/podcast', 'status': 'active'}}}}})

    def __call__(self, cmd, root, extra_env=None, timeout=None):
        self.calls.append((list(cmd), dict(extra_env or {})))
        joined = ' '.join(cmd)
        self.seq.append('sync' if 'batch_log.py' in joined else joined)
        if 'approve_drafts.py' in joined:
            B = cmd[cmd.index(D) + 1]
            if '--apply' in cmd:
                self.approved.add(B)
                return 0, f"{B} approved now 3 | read-back {{'approved': 3}}\nTOTAL {{'approved': 3}}\n"
            if B in self.approved:
                return 0, f"{B} would approve 0 | read-back {{'approved': 3}}\n"
            return 0, f"{B} would approve 3 | read-back {{'draft': 3}}\n"
        if 'dispatch.sh' in joined:
            B = cmd[-1]
            time.sleep(0.01)
            if (extra_env or {}).get('DRY_ONLY') == '1':
                self.report(B, applied=False, dry=True)
                return 0, f'== {B} (dry run only): exit 0'
            if B.endswith(tuple(self.no_apply_report)):
                return 0, f'== {B}: NO REPORT'
            self.report(B, applied=True, dry=False)
            return 0, f'== {B}: tools/ingest/runs/x.json'
        if 'writeback.py' in joined:
            return 0, f'{cmd[2]} enrollments 8\n'
        if 'batch_log.py' in joined:
            raise AssertionError('batch_log.py must never run in the foreground (spawn)')
        raise AssertionError(f'unexpected command {joined}')

    def spawn(self, cmd, root, log):
        """round_dispatch.spawn: the detached Batches tab sync."""
        self.calls.append((list(cmd), {'log': log}))
        self.seq.append('sync' if 'batch_log.py' in ' '.join(cmd) else ' '.join(cmd))
        if self.sync_fails:
            raise OSError('sheet unreachable')
        return 4242

    def kinds(self):
        """(what ran, its batch or day) per call, in order."""
        out = []
        for cmd, env_ in self.calls:
            j = ' '.join(cmd)
            if 'approve_drafts.py' in j:
                out.append(('approve-apply' if '--apply' in cmd else 'approve-dry', cmd[3]))
            elif 'dispatch.sh' in j:
                out.append(('dispatch-dry' if env_.get('DRY_ONLY') == '1' else 'dispatch', cmd[-1]))
            elif 'batch_log.py' in j:
                out.append(('sync', ' '.join(cmd[cmd.index('sync'):])))
            else:
                out.append(('writeback-apply' if '--apply' in cmd else 'writeback', cmd[2]))
        return out


class Env:
    """A fake batch.py: env(), batch_files(), commit_and_push()."""

    def __init__(self, gsheets=None, seq=None):
        self.commits: list[tuple] = []
        self.gsheets = gsheets
        self.seq = seq if seq is not None else []
        self.extra: dict = {}             # more of batch.py's environment (DISPATCH_ONE_DRY_RUN=0, say)

    def commit_and_push(self, files, title, body='', push=True, target='main'):
        self.commits.append((tuple(files), title, push, target))
        self.seq.append(f'commit {title}')
        return 'committed and pushed to main'

    def module(self):
        m = types.SimpleNamespace()
        m.env = lambda: {'SENDING_PROVIDER': 'smartlead', 'GSHEETS_BIN': self.gsheets or '/nonexistent/gsheets',
                         **self.extra}
        m.batch_files = lambda s: [f"tools/planner/runs/{s['plan_date']}-{s['B']}-cursor-state.json"]
        m.commit_and_push = self.commit_and_push
        return m


def synced_after_commit(seq: list[str]) -> bool:
    """Every Batches tab sync comes straight after a commit (stages spec 2026-10-15)."""
    return all(i > 0 and seq[i - 1].startswith('commit ') for i, x in enumerate(seq) if x == 'sync')


def setup(root, env_extra=None, **kw):
    rs = make_round(root)
    scripts = FakeScripts(root, **kw)
    env = Env(seq=scripts.seq)
    env.extra = dict(env_extra or {})
    rd.run, rd.spawn, rd._BATCH = scripts, scripts.spawn, env.module()
    saves = []
    return rs, scripts, env, (lambda r: saves.append(json.loads(json.dumps(r)))), saves


def quiet(fn, *a):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = fn(*a)
    return rc, buf.getvalue()


def gate_case(root, b='b1', approved=3, before=False, review_problem=None, prior=None, **mut):
    """The gate on one fake dry-run report, with one field changed.
    `review_problem`/`prior` pass straight through to rd.gate (ORC-CUR rev 5:
    the review-report-complete check and the earlier runs' pushes by id);
    test_round_dispatch.py covers those cases end to end."""
    B = f'{L}-{b}'
    scripts = FakeScripts(root)
    if not before:
        scripts.approved.add(B)
    scripts.report(B, applied=False, dry=True)
    path = sorted(glob.glob(os.path.join(root, f'tools/ingest/runs/*-{B}-dispatch-dry-check*.json')),
                  key=os.path.getmtime)[-1]
    rep = json.load(open(path))
    plan = json.load(open(os.path.join(root, f'{RUNS}/{D}-{B}-final-plan.json')))
    routing = json.load(open(os.path.join(root, f'{RUNS}/{D}-{B}-final-routing.json')))
    review = json.load(open(os.path.join(root, f'tools/ingest/runs/{T}-{B}-review.json')))
    provider_env = mut.pop('provider_env', 'smartlead')
    for k, v in mut.items():
        if k == 'campaign_status':
            rep['report']['preflight']['campaigns']['c1']['status'] = v
        elif k == 'campaign_flags':
            rep['report']['preflight']['campaigns']['c1']['flags'] = v
        elif k == 'campaign_failures':
            rep['report']['preflight']['campaigns']['c1']['failures'] = v
        elif k == 'provider':
            rep['report']['provider'] = v
        elif k == 'balanced':
            rep['balanced'] = v
        elif k == 'people':
            routing['people'] = v
        elif k == 'same_company':
            for x in plan['picks']:
                x['account_id'] = 'one'
        elif k == 'hold':
            row = {'id': pid(b, v[0]), 'reason': v[1]}
            if len(v) > 2:
                row['detail'] = v[2]
            rep['stages'][2]['stopped'].append(row)
            rep['stages'][2]['passed'] -= 1
        elif k == 'hook_failure':
            leads = rep.setdefault('report', {}).setdefault('preflight', {}).setdefault('leads', {})
            leads.setdefault('failures', []).append(
                {'record_id': pid(b, v[0]), 'code': 'hook_not_approved', 'reason': v[1]})
    g = rd.gate(rep, plan=plan, routing=routing, review=review, approved=approved,
                before_approval=before, provider_env=provider_env, review_problem=review_problem,
                prior=prior)
    return g['ok'], [c['check'] for c in g['checks'] if not c['ok']]


def test_gate_checks_one_at_a_time():
    with tempfile.TemporaryDirectory() as root:
        make_round(root)
        check('clean report passes', gate_case(root), (True, []))
        check('push count off by one', gate_case(root, approved=2), (False, ['push count = approved + content picks']))
        check('approved count unreadable', gate_case(root, approved=None),
              (False, ['push count = approved + content picks']))
        check('inactive campaign', gate_case(root, campaign_status='paused'), (False, ['every routed campaign active']))
        # 10-14 cursor-oct14a-b1: a Draft flagged draft_needs_activation is the
        # push-then-activate order, not a fault; an unflagged or failing one is.
        check('flagged Draft passes', gate_case(root, campaign_status='draft',
                                                campaign_flags=['preflight:draft_needs_activation']), (True, []))
        check('unflagged Draft fails', gate_case(root, campaign_status='draft'),
              (False, ['every routed campaign active']))
        check('flagged Draft with a failure fails',
              gate_case(root, campaign_status='draft', campaign_flags=['preflight:draft_needs_activation'],
                        campaign_failures=['status is Completed']), (False, ['every routed campaign active']))
        check('wrong provider', gate_case(root, provider='instantly'), (False, ['provider smartlead']))
        check('redacted provider, env says smartlead', gate_case(root, provider='redacted'), (True, []))
        check('redacted provider, env says other', gate_case(root, provider='redacted', provider_env='instantly'),
              (False, ['provider smartlead']))
        check('unbalanced', gate_case(root, balanced=False), (False, ['balanced']))
        check('no allowlist = whole queue', 'routing bounded to this batch' in gate_case(root, people=[])[1], True)
        check('over 4 at one company', gate_case(root, same_company=True), (False, ['at most 4 people per company']))
        check('a Luka rejection is not a surprise (count still checked)',
              gate_case(root, approved=2, hold=(1, 'push:review_rejected')), (True, []))
        check('a held approved person is a surprise',
              gate_case(root, approved=2, hold=(1, 'push:missing_variable')), (False, ['no unexpected holds']))
        check('before approval: drafts held review_pending are expected', gate_case(root, approved=0, before=True),
              (True, []))
        check('after approval: a review_pending hold is a surprise',
              gate_case(root, approved=2, hold=(1, 'push:review_pending')), (False, ['no unexpected holds']))
        # cursor-oct19a-b4: preflight holds a rejected hook as gate:hook_not_approved
        # before push:review_rejected can fire. That is Luka's rejection; a draft is not.
        rejected = "hook_status is 'rejected', must be 'approved' (decisions.md: hook review)"
        check('a rejected hook counts as rejected by Luka',
              gate_case(root, approved=2, hold=(1, 'gate:hook_not_approved', rejected)), (True, []))
        check('a draft hook after approval is still a surprise',
              gate_case(root, approved=2, hold=(1, 'gate:hook_not_approved',
                                                "hook_status is 'draft', must be 'approved'")),
              (False, ['no unexpected holds']))
        check('hook_not_approved with no status is still a surprise',
              gate_case(root, approved=2, hold=(1, 'gate:hook_not_approved')),
              (False, ['no unexpected holds']))
        check('a rejected hook recorded only on the lead failure counts',
              gate_case(root, approved=2, hold=(1, 'gate:hook_not_approved'),
                        hook_failure=(1, rejected)), (True, []))


def ok_line(*batches, words='yes send them'):
    """Grok Bot's relay line (prompt-for-grok-round.md step 5), as the agent passes it."""
    return f'Luka approved round {L}, batches {",".join(batches)}: "{words}"'


def test_approval_refusals():
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root)
        bad = ('', None, 'approved round tst-r10', 'tst-r1 looks fine', 'hold tst-r1', 'yes send it', 'approved',
               'approved round tst-r1',                                   # free text, not the relay line
               ok_line('b1', 'b2').replace(L, 'tst-r10'),                 # another round
               ok_line('b1', 'b2', words='all except b2'), ok_line('b1', 'b2', words='no, do not send, hold b2'),
               ok_line('b1', 'b2', words="I haven't approved b2"), ok_line('b1', 'b2', words='not approved yet'),
               ok_line('b1'))                                             # names fewer batches than dispatched
        for text in bad:
            rc, out = quiet(rd.dispatch, rs, save, ['b1', 'b2'], True, text, root)
            check(f'refused {text!r}', rc, 1)
            has(f'refusal printed {text!r}', out, 'REFUSED')
        rc, out = quiet(rd.dispatch, rs, save, [], True, ok_line('b1', 'b2'), root)
        check('no batches named: refused', (rc, 'no batches named' in out), (1, True))
        check('refusals ran nothing', scripts.calls, [])
        check('refusals saved nothing', saves, [])
        check('no approval recorded', rs.get('approval'), None)
        # 10-15 parity audit: "approved, no changes" was refused for its "no"
        for words in ('approved, no changes', 'approved all, no edits needed', 'No changes. Send them.',
                      'yes, no further changes from me', 'all good, no notes'):
            check(f'an approving "no" passes: {words!r}', rd.refuse_approval(ok_line('b1', 'b2', words=words), L,
                                                                             ['b1', 'b2']), None)
        for words in ('no, changes needed', 'no changes to b1, hold b2', 'approved, no changes, but not b2',
                      'not approved, no changes', 'no changes yet, wait', "no edits but don't send b2", 'no'):
            check(f'a real hold or negation still refused: {words!r}',
                  rd.refuse_approval(ok_line('b1', 'b2', words=words), L, ['b1', 'b2']) is not None, True)
        check('the exact Grok template passes', rd.refuse_approval(
            f'Luka approved round `{L}`, batches b1,b2: "yes send them". Run the dispatch section of AGENT-round.md.',
            L, ['b1', 'b2']), None)
        check('<L>-bN names work in the line', rd.approval_batches(ok_line(f'{L}-b1', 'b2'), L), ['b1', 'b2'])


def test_not_in_review_refusal():
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root)
        p = os.path.join(root, rs['state_paths']['b2'])
        s = json.load(open(p))
        s['stages']['finish']['status'] = 'running'
        json.dump(s, open(p, 'w'))
        rc, out = quiet(rd.dispatch, rs, save, ['b1', 'b2'], True, ok_line('b1', 'b2'), root)
        check('batch not in review refused', rc, 1)
        has('names the batch', out, 'not in review yet: tst-r1-b2')
        check('nothing ran', scripts.calls, [])
        rc, out = quiet(rd.dispatch, rs, save, ['b9'], True, ok_line('b9'), root)
        check('unknown batch refused', rc, 1)


def test_gate_stop_holds_later_batches():
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root, bad=('b1',))
        rc, out = quiet(rd.dispatch, rs, save, ['b1', 'b2'], True, ok_line('b1', 'b2'), root)
        check('gate failure returns 1', rc, 1)
        has('stop reason printed', out, 'STOPPED at tst-r1-b1: gate failed')
        has('the surprise is named', out, 'Ann Lee preflight:in_campaign')
        check('b1 approved, gated, never dispatched; b2 untouched', [k for k in scripts.kinds() if k[0] != 'sync'],
              [('approve-apply', 'tst-r1-b1'), ('dispatch-dry', 'tst-r1-b1')])
        check('b1 recorded stopped', rs['dispatch']['b1']['status'], 'stopped')
        check('b2 has no dispatch record', 'b2' in rs['dispatch'], False)
        check('approval recorded with its batches', (rs['approval']['text'], rs['approval']['batches']),
              (ok_line('b1', 'b2'), ['b1', 'b2']))
        check('the approval, the approved drafts, the gate and the stop: each committed, then synced',
              [c[1] for c in env.commits],
              ['tst-r1 (cursor round): approval for b1, b2', 'tst-r1 (cursor round): tst-r1-b1 drafts approved',
               'tst-r1 (cursor round): tst-r1-b1 dispatch gate', 'tst-r1 (cursor round): tst-r1-b1 dispatch stopped'])
        check('the approval commit carries both batches\' files (the round state among them)',
              len(env.commits[0][0]), 2)
        check('every sync after its commit', (synced_after_commit(scripts.seq), scripts.seq.count('sync')), (True, 4))
        check('the stop syncs at once (min 0); the approval, approved drafts and gate throttled 120 s',
              [x.split()[-1] for k, x in scripts.kinds() if k == 'sync'], ['120', '120', '120', '0'])


def test_apply_then_resume_is_idempotent():
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root)
        rc, out = quiet(rd.dispatch, rs, save, ['b1', 'b2'], True, ok_line('b1', 'b2'), root)
        check('dispatch ok', rc, 0)
        has('final line', out, 'DISPATCHED 2 batches (2 this run, 0 already done)')
        has('gate passed', out, 'tst-r1-b1 gate: PASS')
        has('pushed/held printed', out, 'tst-r1-b1: pushed 4, held 2')
        check('one batch at a time, in order, a Batches tab sync at the approval and at every status change',
              [k for k, _ in scripts.kinds()],
              ['sync'] + ['approve-apply', 'sync', 'dispatch-dry', 'sync', 'sync', 'dispatch', 'sync'] * 2)
        check('every sync is the throttled one', {x for k, x in scripts.kinds() if k == 'sync'},
              {'sync --apply --quiet --min-interval-s 120'})
        has('the sync prints one line', out, 'batch_log: sync started')
        check('never in the foreground, output to the round log',
              {e.get('log') for c, e in scripts.calls if 'batch_log.py' in ' '.join(c)},
              {f'{RUNS}/{D}-{L}-round.log'})
        check('both done', [rs['dispatch'][b]['status'] for b in ('b1', 'b2')], ['done', 'done'])
        check('pushed recorded', rs['dispatch']['b2']['pushed'], 4)
        check('day recorded (local date, as dispatch stamps it)', rs['dispatch']['b1']['day'],
              time.strftime('%Y-%m-%d'))
        check('a commit at the approval and at every status change', [c[1] for c in env.commits],
              ['tst-r1 (cursor round): approval for b1, b2']
              + [f'tst-r1 (cursor round): tst-r1-{b} {x}' for b in ('b1', 'b2')
                 for x in ('drafts approved', 'dispatch gate', 'dispatching', 'dispatched')])
        check('every sync straight after its commit', synced_after_commit(scripts.seq), True)
        check('the approved drafts are committed before the gate runs',
              scripts.seq.index('commit tst-r1 (cursor round): tst-r1-b1 drafts approved')
              < next(i for i, x in enumerate(scripts.seq) if 'dispatch.sh' in x), True)
        seen = [x['dispatch']['b1'].get('status') for x in saves if 'b1' in (x.get('dispatch') or {})]
        check('b1 saved at each step: approved (no status yet), gate, dispatching, done',
              [x for i, x in enumerate(seen) if i == 0 or seen[i - 1] != x], [None, 'gate', 'dispatching', 'done'])
        first = rs['approval']
        n_calls = len(scripts.calls)
        again = ok_line('b1', 'b2', words='send them, go')
        rc, out = quiet(rd.dispatch, rs, save, ['b1', 'b2'], True, again, root)
        check('re-run ok', rc, 0)
        check('re-run ran no script; the new approval line is committed and synced',
              [k for k, _ in scripts.kinds()[n_calls:]], ['sync'])
        has('re-run skips', out, 'already dispatched, skipped')
        has('re-run final line', out, 'DISPATCHED 2 batches (0 this run, 2 already done)')
        check('first approval kept, the second line recorded too',
              (rs['approval']['text'], rs['approval']['at'], rs['approval']['texts']),
              (first['text'], first['at'], [ok_line('b1', 'b2'), again]))


def test_missing_dispatch_report_stops():
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root, no_apply_report=('b1',))
        rc, out = quiet(rd.dispatch, rs, save, ['b1', 'b2'], True, ok_line('b1', 'b2'), root)
        check('no applied report returns 1', rc, 1)
        check('b1 failed', rs['dispatch']['b1']['status'], 'failed')
        check('b2 never started', 'b2' in rs['dispatch'], False)
        check('the failed stop syncs at once (min 0)', [x for k, x in scripts.kinds() if k == 'sync'][-1],
              'sync --apply --quiet --min-interval-s 0')


def test_adopt_report_of_lost_run():
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root)
        rs['dispatch']['b1'] = {'status': 'dispatching', 'dispatch_started': time.time() - 5}
        scripts.approved.add('tst-r1-b1')
        scripts.report('tst-r1-b1', applied=True, dry=False)
        rc, out = quiet(rd.dispatch, rs, save, ['b1'], True, ok_line('b1'), root)
        check('adopted ok', rc, 0)
        has('adoption printed', out, 'adopting the dispatch report a lost run wrote')
        check('nothing re-run, only the Batches tab synced (approval, done)', [k for k, _ in scripts.kinds()],
              ['sync', 'sync'])
        check('done', rs['dispatch']['b1']['status'], 'done')


def test_resume_after_kill_inside_dispatch():
    """Killed inside dispatch.sh before its report: the re-run gates again,
    and the people the lost run pushed (push:already_enrolled) count as pushed,
    not as surprises. Without that history they still fail the gate."""
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root, enrolled=('b1',))
        rs['dispatch']['b1'] = {'status': 'dispatching', 'dispatch_started': time.time() - 5}
        rc, out = quiet(rd.dispatch, rs, save, ['b1'], True, ok_line('b1'), root)
        check('resumed dispatch passes the gate and finishes', (rc, rs['dispatch']['b1']['status']), (0, 'done'))
        has('the lost run named', out, '2 already pushed by the lost run')
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root, enrolled=('b1',))
        rc, out = quiet(rd.dispatch, rs, save, ['b1'], True, ok_line('b1'), root)
        check('already-enrolled on a fresh dispatch is still a surprise', (rc, rs['dispatch']['b1']['status']),
              (1, 'stopped'))


def test_dry_mode_previews_only():
    """One dispatch dry run per batch (2026-10-16): the preview runs only
    approve_drafts.py's dry run; the gate's dry run happens once, in the
    apply run, right before the push. DISPATCH_ONE_DRY_RUN=0 is the old
    preview, gate included."""
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root)
        rc, out = quiet(rd.dispatch, rs, save, ['tst-r1-b1'], False, ok_line('b1'), root)
        check('preview ok before approval', rc, 0)
        has('drafts to approve are counted', out, '3 drafts would be approved by the --apply run')
        has('the gate is named as running at the push', out, 'tst-r1-b1 gate: not previewed (one dry run per batch)')
        has('dry final line', out, 'DRY RUN: 1 of 1 batches ready')
        check('preview: approve without --apply only, no dispatch dry run, plus the syncs',
              [k for k, _ in scripts.kinds()], ['sync', 'approve-dry', 'sync'])
        check('dry recorded, not done, no gate', (rs['dispatch']['b1']['status'], rs['dispatch']['b1']['gate']),
              ('dry', None))
        check('the approval and the dry status committed, each before its sync', [c[1] for c in env.commits],
              ['tst-r1 (cursor round): approval for b1', 'tst-r1 (cursor round): tst-r1-b1 dispatch dry run'])
        check('every sync straight after its commit', synced_after_commit(scripts.seq), True)
        # then the apply: exactly ONE dispatch dry run (the gate's) before the push
        rc, out = quiet(rd.dispatch, rs, save, ['b1'], True, ok_line('b1'), root)
        check('apply after the preview ok', (rc, rs['dispatch']['b1']['status']), (0, 'done'))
        check('preview + apply: one dispatch dry run in all, right before the push',
              [k for k in scripts.kinds() if k[0] != 'sync'],
              [('approve-dry', 'tst-r1-b1'), ('approve-apply', 'tst-r1-b1'), ('dispatch-dry', 'tst-r1-b1'),
               ('dispatch', 'tst-r1-b1')])
    with tempfile.TemporaryDirectory() as root:
        # an approve_drafts dry run that cannot be read is not ready
        rs, scripts, env, save, saves = setup(root)
        real = scripts.__call__

        def broken(cmd, root_, extra_env=None, timeout=None):
            if 'approve_drafts.py' in ' '.join(cmd):
                scripts.calls.append((list(cmd), dict(extra_env or {})))
                return 2, 'Traceback: attio down'
            return real(cmd, root_, extra_env, timeout)
        rd.run = broken
        rc, out = quiet(rd.dispatch, rs, save, ['b1'], False, ok_line('b1'), root)
        check('preview: unreadable approve dry run is exit 1', rc, 1)
        has('preview: the failure printed', out, '[FAIL] approve_drafts.py dry run: exit 2')
        has('preview: 0 of 1 ready', out, 'DRY RUN: 0 of 1 batches ready')
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root, env_extra={'DISPATCH_ONE_DRY_RUN': '0'})
        rc, out = quiet(rd.dispatch, rs, save, ['tst-r1-b1'], False, ok_line('b1'), root)
        check('off switch: dry gate passes before approval', rc, 0)
        has('off switch: drafts awaiting approval are expected', out, '3 drafts awaiting approval')
        has('off switch: dry final line', out, 'DRY RUN: gate passed for 1 of 1 batches')
        check('off switch: approve without --apply and DRY_ONLY dispatch, plus the syncs',
              [k for k, _ in scripts.kinds()], ['sync', 'approve-dry', 'dispatch-dry', 'sync'])
        check('off switch: dry recorded with its gate', (rs['dispatch']['b1']['status'],
                                                        rs['dispatch']['b1']['gate']['ok']), ('dry', True))


def test_dispatch_lock_refuses_second():
    import fcntl
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root)
        lock = os.environ['DISPATCH_LOCK_PATH']
        with open(lock, 'a+') as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            rc, out = quiet(rd.dispatch, rs, save, ['b1', 'b2'], True, ok_line('b1', 'b2'), root)
            fcntl.flock(fh, fcntl.LOCK_UN)
        check('second dispatch refused', rc, 1)
        has('lock named', out, 'another dispatch is running')
        check('nothing ran under the lock', scripts.calls, [])


def test_writeback():
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root)
        rc, out = quiet(rd.writeback, rs, save, False, root)
        check('writeback refused before any dispatch', rc, 1)
        has('refusal', out, 'no batch of this round is dispatched yet')
        check('nothing ran', scripts.calls, [])
        rs['dispatch'] = {'b1': {'status': 'done', 'day': '2026-10-13', 'report': 'x'},
                          'b2': {'status': 'stopped'}}
        rc, out = quiet(rd.writeback, rs, save, True, root)
        check('--apply refused without a gsheets helper', rc, 1)
        check('still nothing ran', scripts.calls, [])
        rc, out = quiet(rd.writeback, rs, save, False, root)
        check('dry writeback ok', rc, 0)
        check('writeback for the dispatch day, dry', scripts.kinds(), [('writeback', '2026-10-13')])
        check('recorded', (rs['writeback']['status'], rs['writeback']['day']), ('dry', '2026-10-13'))
        has('tail kept', rs['writeback']['tail'], 'enrollments 8')
        helper = os.path.join(root, 'gsheets')
        open(helper, 'w').close()
        env.gsheets = helper
        rd._BATCH = env.module()
        rc, out = quiet(rd.writeback, rs, save, True, root)
        check('apply with a helper', (rc, scripts.kinds()[-1]), (0, ('writeback-apply', '2026-10-13')))
        check('written', rs['writeback']['status'], 'written')


def test_log_sync_is_detached():
    """The real spawn: dispatch never waits on batch_log.py (a full sync under
    Attio 429s takes minutes). It runs from the repo root with batch.py's
    environment, no stdin, in its own session, output in the round log."""
    with tempfile.TemporaryDirectory() as root:
        rs = make_round(root)
        out = os.path.join(root, 'synced.json')
        fake = os.path.join(root, 'context/process/workflows/batch/batch_log.py')
        os.makedirs(os.path.dirname(fake), exist_ok=True)
        with open(fake, 'w') as f:
            f.write('import json, os, sys, time\ntime.sleep(1)\n'
                    f'json.dump({{"argv": sys.argv[1:], "cwd": os.getcwd(), "env": os.environ.get("FAKE_BATCH_ENV"), '
                    f'"stdin": sys.stdin.read(), "sid": os.getsid(0) == os.getpid()}}, open({out!r}, "w"))\n'
                    'print("batch_log: Batches 9 rows written")\n')
        m = types.SimpleNamespace(env=lambda: dict(os.environ, FAKE_BATCH_ENV='batch'))
        real = rd.spawn, rd._BATCH
        rd.spawn, rd._BATCH = REAL_SPAWN, m
        try:
            t0 = time.time()
            rc, said = quiet(rd.log_sync, rs, root, 0)
            took = time.time() - t0
        finally:
            rd.spawn, rd._BATCH = real
        check('returns at once', took < 0.8, True)
        check('one line', said.strip(), 'batch_log: sync started')
        for _ in range(100):
            if os.path.exists(out) and os.path.getsize(out):
                break
            time.sleep(0.1)
        time.sleep(0.2)
        got = json.load(open(out))
        check('the sync ran: args, repo root, batch env, no stdin, own session',
              (got['argv'], os.path.realpath(got['cwd']), got['env'], got['stdin'], got['sid']),
              (['sync', '--apply', '--quiet', '--min-interval-s', '0'], os.path.realpath(root), 'batch', '', True))
        time.sleep(0.2)
        log = open(os.path.join(root, f'{RUNS}/{D}-{L}-round.log')).read()
        has('its output in the round log', log, 'batch_log: Batches 9 rows written')


def test_sync_failure_never_fails_dispatch():
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root, sync_fails=True)
        rc, out = quiet(rd.dispatch, rs, save, ['b1'], True, ok_line('b1'), root)
        check('dispatch ok although the sync raised', (rc, rs['dispatch']['b1']['status']), (0, 'done'))
        has('one batch_log line', out, 'batch_log: sync not run (OSError: sheet unreachable)')


class FakeAttio:
    rows = [('2026-10-14', 'Email', 'sales/x'), ('2026-10-14', 'Email', 'content/y'),
            ('2026-10-14', 'LinkedIn', 'li/podcast/z'), ('2026-10-15', 'Email', 'sales/x')]

    def query(self, obj, flt):
        return [{'enrolled_date': d, 'channel': c, 'campaign_name': n} for d, c, n in self.rows]

    @staticmethod
    def value(rec, key):
        return rec.get(key)


def test_writeback_never_writes_e():
    """writeback.py (E cells are SUMIFS formulas over the Batches tab since
    2026-10-15) never calls GsheetsCLI.update on a month tab: with --apply it
    hands the adjust, the sync and the verify to batch_log.py, and only reads
    the month tab back. An adjustment already recorded is not added twice."""
    sys.path.insert(0, REPO)
    from tools.ingest import attio as attio_mod
    from tools.planner import sheet as sh
    spec = importlib.util.spec_from_file_location('wb_under_test', os.path.join(REPO, W_BATCH, 'writeback.py'))
    wb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wb)
    header = ['', 'Oct 14', '', 'Oct 15', '']
    tab = [header, ['', 'P', 'E', 'P', 'E'], ['Podcast', '5', '0'], ['Mentorship', '5', '0'],
           ['Sales', '10', '1'], ['Content', '10', '0'], ['Total', '30', '1'], [], ['LinkedIn'],
           ['Podcast LinkedIn', '4', '1']]
    updates, cmds = [], []
    real = (sh.GsheetsCLI.get, sh.GsheetsCLI.update, attio_mod.Attio.value, wb.batch_log, wb.ROOT)
    with tempfile.TemporaryDirectory() as root:
        try:
            sh.GsheetsCLI.get = lambda self, a1: tab
            sh.GsheetsCLI.update = lambda self, a1, values: updates.append(a1)
            attio_mod.Attio.value = staticmethod(FakeAttio.value)
            wb.batch_log = lambda args: cmds.append(list(args)) or 0
            wb.ROOT = root
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = wb.main(['2026-10-14', '--adjust', 'Email:content=-2', '--apply'], attio=FakeAttio())
                rc2 = wb.main(['2026-10-14', '--adjust', 'Email:content=-2', '--apply'], attio=FakeAttio())
                rc3 = wb.main(['2026-10-14'], attio=FakeAttio())
            out = buf.getvalue()
        finally:
            sh.GsheetsCLI.get, sh.GsheetsCLI.update, attio_mod.Attio.value, wb.batch_log, wb.ROOT = real
    check('exit codes', (rc, rc2, rc3), (0, 0, 0))
    check('never a sheet update, month tab or any other', updates, [])
    check('apply: adjust, sync --strict, verify; the re-run skips the recorded adjust; dry: sync, verify', cmds, [
        ['adjust', '--day', '2026-10-14', '--lane', 'Email:content', '--n', '-2', '--note',
         'writeback --adjust (paused before sending)', '--apply'],
        ['sync', '--apply', '--strict'], ['verify', '--day', '2026-10-14'],
        ['sync', '--apply', '--strict'], ['verify', '--day', '2026-10-14'],
        ['sync'], ['verify', '--day', '2026-10-14']])
    has('the re-run says the adjust is recorded', out, 'already recorded for 2026-10-14')
    has('E read back next to Attio', out, 'Sales | 1 | 1')
    has('LinkedIn lane counted from li/<lane>', out, 'Podcast LinkedIn | 1 | 1')
    has('dry run says so', out, 'dry run: nothing written')


def test_writeback_verify_mismatch_exits_1():
    sys.path.insert(0, REPO)
    from tools.planner import sheet as sh
    spec = importlib.util.spec_from_file_location('wb_under_test2', os.path.join(REPO, W_BATCH, 'writeback.py'))
    wb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wb)
    wb.batch_log = lambda args: 1 if args[0] == 'verify' else 0
    wb.attio_counts = lambda day, attio=None: {}
    wb.sheet_e = lambda day, client=None: 'no helper'
    real = sh.e_cells_are_formulas
    try:
        sh.e_cells_are_formulas = lambda client, day: True     # never the live sheet
        with redirect_stdout(io.StringIO()):
            check('apply + mismatch -> exit 1', wb.main(['2026-10-14', '--apply']), 1)
            check('dry + mismatch -> exit 0 (printed only)', wb.main(['2026-10-14']), 0)
    finally:
        sh.e_cells_are_formulas = real


def test_writeback_falls_back_before_setup():
    """Before `batch_log.py setup --apply` there is no Batches tab and E is
    still plain values that nothing else updates: writeback.py writes E the
    old way (Attio + --adjust, force) and says so, instead of syncing a tab
    that does not exist and leaving E stale. Once the tab exists the planner's
    own write_executed refuses (test_sheet_writeback)."""
    sys.path.insert(0, REPO)
    from tools.ingest import attio as attio_mod
    from tools.planner import sheet as sh
    spec = importlib.util.spec_from_file_location('wb_under_test3', os.path.join(REPO, W_BATCH, 'writeback.py'))
    wb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wb)
    header = ['', 'Oct 14', '', 'Oct 15', '']
    tab = [header, ['', 'P', 'E', 'P', 'E'], ['Podcast', '5', '0'], ['Mentorship', '5', '0'],
           ['Sales', '10', '7'], ['Content', '10', '0'], ['Total', '30', '1'], [], ['LinkedIn'],
           ['Podcast LinkedIn', '4', '0']]

    def get(self, a1):
        if a1.startswith('Batches!'):
            raise sh.SheetError('Unable to parse range: Batches!A1:A1')
        return tab
    updates, cmds = [], []
    real = (sh.GsheetsCLI.get, sh.GsheetsCLI.update, attio_mod.Attio.value, wb.batch_log)
    try:
        sh.GsheetsCLI.get = get
        sh.GsheetsCLI.update = lambda self, a1, values: updates.append((a1, values))
        attio_mod.Attio.value = staticmethod(FakeAttio.value)
        wb.batch_log = lambda args: cmds.append(list(args)) or 0
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = wb.main(['2026-10-14', '--adjust', 'Email:sales=-1', '--apply'], attio=FakeAttio())
            n = len(updates)
            rc2 = wb.main(['2026-10-14'], attio=FakeAttio())
        out = buf.getvalue()
    finally:
        sh.GsheetsCLI.get, sh.GsheetsCLI.update, attio_mod.Attio.value, wb.batch_log = real
    check('fallback exit codes', (rc, rc2), (0, 0))
    check('batch_log.py never called in the fallback', cmds, [])
    check('E written the old way: Content 1, LI Podcast 1; Sales = Attio 1 - 1 adjusted = 0 is not written',
          sorted((a1, v[0][0]) for a1, v in updates), [("'Oct 2026'!C10", 1), ("'Oct 2026'!C6", 1)])
    check('dry fallback writes nothing', len(updates), n)
    has('fallback says so loudly', out, 'the Batches tab does not exist yet')
    has('fallback prints the adjust to keep after setup', out, 'adjust --day 2026-10-14 --lane Email:sales --n -1')


# ------------------------------------------------------------------ parity (10-15 audit)

AS_OF = rr.date(2026, 10, 13)
SLOW = 'sales/Leasing/L4/C-suite/11-250/slow-listing'
CONTENT = 'content/Leasing/L4/C-suite/11-250/advice'
LI = 'li/podcast/L4/luka/no-note'


def add_parity_files(root):
    """On top of make_round: an allocation and a fill funnel for b1, a
    preflight file, and one of each hard rule-breaker and research flag.
      b1-p1 (draft): a1's listing researched at 60 days on 10-01 -> 72 by 10-13
      b1-p3 (draft, approved by Luka in Attio): its stamped opener says 85 days
      b2-p3 (draft), b2-p4 (content), b2-p5 (no email): pre-check out_not_pm, senior living
      b2-p2 (draft): the opener writer held him, 'retired'
      b2-p6 (LinkedIn): the judge held him, 'gone from the company'
      b1-p6 (LinkedIn, stamped hook): identify confirmed but 'Do not treat Fay as the founder'
    and b1's account a1 has a full name the p3 email repeats."""
    B1, B2 = f'{L}-b1', f'{L}-b2'
    plan_p = os.path.join(root, f'{RUNS}/{D}-{B1}-final-plan.json')
    plan = json.load(open(plan_p))
    for p in plan['picks']:
        p['campaign_row'] = 13 if p['channel'] == 'LinkedIn' else (6 if p['lane'] == 'content' else 2)
    plan['allocation'] = {'groups': [
        {'persona': 'C-suite', 'size': 2, 'rows': [
            {'row': 2, 'name': SLOW, 'status': 'Live', 'share': 50.0, 'quota': 1, 'assigned': 1},
            {'row': 6, 'name': CONTENT, 'status': 'Live', 'share': 50.0, 'quota': 1, 'assigned': 0}]},
        {'persona': 'C-suite', 'size': 1, 'rows': [
            {'row': 13, 'name': LI, 'status': 'Live', 'share': 8.0, 'quota': 1, 'assigned': 1}]}],
        'walk': {'landed': [{'head': SLOW, 'row': SLOW, 'count': 1}, {'head': LI, 'row': LI, 'count': 1}]}}
    w(root, f'{RUNS}/{D}-{B1}-final-plan.json', plan)
    run_p = os.path.join(root, f'{RUNS}/{T}-{B1}-final.json')
    run = json.load(open(run_p))
    run['stages'].append({'name': 'fill', 'arrived': 20, 'passed': 6, 'stopped': (
        [{'id': f'n{i}', 'reason': 'fill:no_persona'} for i in range(3)]
        + [{'id': f't{i}', 'reason': 'fill:level_taken'} for i in range(8)]
        + [{'id': 'r0', 'reason': 'fill:no_row_fits'}, {'id': 'l0', 'reason': 'fill:lookup_failed'},
           {'id': 'l1', 'reason': 'fill:left_company'}])})
    w(root, f'{RUNS}/{T}-{B1}-final.json', run)
    w(root, f'tools/research/runs/{T}-{B1}-listings-facts.json', {'facts': [
        {'account_id': 'b1-a0', 'name': 'listing_category', 'value': 'with_days', 'found_at': '2026-10-01'},
        {'account_id': 'b1-a0', 'name': 'listing_name', 'value': 'the Lenox 1-bed', 'found_at': '2026-10-01'},
        {'account_id': 'b1-a0', 'name': 'listing_days', 'value': '60', 'found_at': '2026-10-01'},
        {'account_id': 'b1-a1', 'name': 'listing_category', 'value': 'none'}]})
    w(root, f'tools/research/runs/{T}-{B1}-openers-openers-stamp.json', {'report': {'writes': [
        {'record_id': pid('b1', 1), 'outreach_hook': 'The Lenox floor plan is up for rent.'},
        {'record_id': pid('b1', 3), 'outreach_hook': 'The Elm 2-bed has been listed for 85 days.'}]}})
    w(root, f'tools/research/runs/{T}-{B1}-hooks/responses/identify-01.json', {'people': [
        {'key': pid('b1', 6), 'identity': 'confirmed', 'company_matches': True,
         'notes': 'Two profiles. Do not treat Fay as the founder.'},
        {'key': pid('b1', 1), 'identity': 'confirmed', 'company_matches': True,
         'notes': 'Same person. A different person shares the name. Not retired.'}]})
    rv_p = os.path.join(root, f'tools/ingest/runs/{T}-{B1}-review.json')
    rv = json.load(open(rv_p))
    rv['report']['review']['renders'][2]['text'] = ('Campaign: c1\n\nSubject: hi\n\nHi Cara,\n\nWho runs leasing at '
                                                   'Cara Holdings Management Company?')
    w(root, f'tools/ingest/runs/{T}-{B1}-review.json', rv)
    w(root, f'tools/finder/runs/{T}-{L}-accounts.csv',
      'record_id,attio_name,site_name\nb1-a1,Cara Holdings Management Company,\n')
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=['record_id', 'company_domain', 'icp_verdict', 'icp_evidence'])
    wr.writeheader()
    wr.writerow({'record_id': 'b2-a1', 'company_domain': 'acc1-b2.com', 'icp_verdict': 'out_not_pm',
                 'icp_evidence': 'a senior living community operator in Tampa'})
    w(root, f'tools/finder/runs/{T}-{L}-precheck-identity.csv', buf.getvalue())
    w(root, f'tools/research/runs/{T}-{B2}-openers-openers-ingest.json', {'stages': [{'name': 'openers', 'stopped': [
        {'id': pid('b2', 2), 'reason': 'openers:held_by_writer',
         'detail': 'retired: his LinkedIn headline reads Retired after 40 yrs'}]}]})
    w(root, f'tools/research/runs/{T}-{B2}-hooks/state.json', {'cost': {'exa_usd': 0.03}, 'people': {
        pid('b2', 6): {'status': 'stopped', 'person': {'name': 'Fay Oz'},
                       'stop': {'stage': 'judge', 'reason': 'judge:hold',
                                'detail': 'gone from the company: she joined another firm in 2025. Not retired.'}}}})
    w(root, f'{RUNS}/{D}-{L}-preflight.json', {'at': f'{T}T09:00:30Z', 'vendor_health': {
        'flags': ['Prospeo: 12 calls and 0 finds in the last 24h'], 'table': ['```', 'Vendor table', '```'],
        'notes': ['InboxKit: no key on this machine (not a batch vendor), not read']},
        'demand': {'plan_today': T, 'planned': {'Email': {'Sales': 10, 'Podcast': 5}, 'LinkedIn': {'Podcast LinkedIn': 4}}},
        'linkedin_engine': {'campaigns': 9, 'live': 6, 'seats_sending': ['luka', 'mahan'],
                            'dry_run': 'not readable from the facade'}})


def test_parity_report_blocks():
    with tempfile.TemporaryDirectory() as root:
        rs = make_round(root)
        add_parity_files(root)
        hits = rr.rule_breakers(rs, root, AS_OF)
        check('hard rule-breakers: who, which rule, whose draft', sorted((h['B'][-2:], h['record_id'], h['rule'],
                                                                           h['draft']) for h in hits),
              sorted([('b1', pid('b1', 1), 'listing_70', True), ('b1', pid('b1', 3), 'listing_70', True),
                      ('b2', pid('b2', 3), 'senior_nonprofit', True), ('b2', pid('b2', 4), 'senior_nonprofit', False),
                      ('b2', pid('b2', 5), 'senior_nonprofit', False), ('b2', pid('b2', 2), 'left_firm', True),
                      ('b2', pid('b2', 6), 'left_firm', False)]))
        text = rr.text(rs, root, AS_OF)
        top = text.split('## Headline')[0]
        has('vendor health leads the report', top, '## Vendor health (before the round)')
        has('vendor red flag at the top', top, '**RED FLAGS (1)**\n- Prospeo: 12 calls and 0 finds in the last 24h')
        has('vendor table at the top', top, 'Vendor table')
        has('plan day P from the preflight', top, 'Plan day 2026-10-13: Email P 15; LinkedIn P 4.')
        has('engine status, dryRun not readable', top, 'LinkedIn engine: 6 of 9 campaigns live, seats sending luka, mahan')
        check('vendor block before the hold block', top.index('## Vendor health') < top.index('## Hold these'), True)
        has('hold block at the top', top, '## Hold these before approving')
        has('listing age from the facts', top, 'listing over 70 days | listing facts: listing_days 60 on 2026-10-01, '
                                               'so 72 days by 2026-10-13')
        has('a 70+ day count in a stamped opener', top, 'the stamped opener says "')
        has('senior living from the pre-check', top, 'senior/nonprofit housing | pre-check: pre-check out_not_pm: a senior')
        has('writer hold: retired', top, '| person left the firm | opener writer hold: retired:')
        has('a held LinkedIn pick is listed, not rejected', top, 'LinkedIn: not an email draft, not rejected here')
        has('a non-draft is held already', top, 'held already: no email draft')
        has('a preview says not rejected yet', top, 'not rejected yet (report preview)')
        has('research flag: do not treat', top, '| b1 | Fay Oz | Acct 0 b1 | Do not treat |')
        check('"Not retired" and "a different person" are no flag', '| Ann Lee |' in top.split('Research flags')[1], False)
        has('plan by campaign: v5 columns', text, '| Campaign | Target % | Allotted | Final | Final % of level |')
        has('plan row in tab order, its label', text, '| C-suite sales · with days | 50% | 1 | 1 | 100% |')
        has('a lost quota is a gap line', text, '- C-suite content: 1 of 1 had no campaign that fits (fill:no_row_fits')
        has('LinkedIn rows by name', text, f'| {LI} (LinkedIn) | 8% | 1 | 1 | 100% |')
        has('plan line', text, '**Plan: 6 people across 2 accounts**')
        has('funnel', text, 'Funnel: 20 people in the bank for these accounts → 3 no_persona → 8 level_taken (benched '
                            'for later batches) → 1 no_row_fits → 2 other stops → 6 picks → 4 with email.')
        has('content picks by name and company', text, 'Content picks (template copy, go out with the approval): 1; with '
                                                       'an email: Dan Wu (Acct 1 b1).')
        has('b2 without an allocation keeps the old table', text, '### Level | Lane | Use case | People')
        has('ICP Out list in check 4', text, 'short-term rentals (STR), housing authorities, nonprofit housing and senior '
                                             'living are Out')
        has('check 6: full company name', text, '| Cara Diaz | Cara Holdings Management Company | rendered email |')
        has('check 6 when clean', text, 'Code found no full company name in the rendered emails')


class RuleAttio:
    """people records by id; merge honours dry_run, like tools.ingest.attio."""

    def __init__(self, status: dict, dry_run: bool, log: list):
        self.status, self.dry_run, self.log = status, dry_run, log

    def by_ids(self, obj, ids):
        return {i: {'values': {'hook_status': [{'option': {'title': self.status[i]}}],
                               'review_email': [{'value': 'Hi'}]}} for i in ids if i in self.status}

    def merge(self, obj, rid, values):
        self.log.append((rid, values, self.dry_run))
        if not self.dry_run:
            self.status[rid] = values['hook_status']


def test_reject_rule_breakers():
    with tempfile.TemporaryDirectory() as root:
        rs, scripts, env, save, saves = setup(root)
        add_parity_files(root)
        status = {pid('b1', 1): 'draft', pid('b1', 3): 'approved', pid('b2', 2): 'draft', pid('b2', 3): 'draft'}
        writes: list = []
        real = rd.attio_client
        try:
            rd.attio_client = lambda root_, dry_run: RuleAttio(status, dry_run, writes)
            rec = rd.reject_rule_breakers(rs, root, apply=False, as_of=AS_OF)
            check('dry: nothing written, said so', (rec['status'], [x for x in writes if not x[2]],
                                                    rec['by_id'][pid('b1', 1)]), ('dry', [], 'would reject (dry run)'))
            writes.clear()
            rec = rd.reject_rule_breakers(rs, root, as_of=AS_OF)
            check('only the drafts, only hook_status, only draft -> rejected',
                  sorted((r, v) for r, v, dry in writes if not dry),
                  sorted([(pid('b1', 1), {'hook_status': 'rejected'}), (pid('b2', 2), {'hook_status': 'rejected'}),
                          (pid('b2', 3), {'hook_status': 'rejected'})]))
            check('done, read back', (rec['status'], rec['hits'], rec['drafts']), ('done', 7, 4))
            check('Luka\'s approval left as is', (status[pid('b1', 3)], rec['by_id'][pid('b1', 3)]),
                  ('approved', 'approved in Attio by Luka: left as is, Luka decides'))
            check('a rejected draft says so', rec['by_id'][pid('b2', 3)], 'rejected in Attio (hook_status draft -> rejected)')
            log = json.load(open(os.path.join(root, rec['log'])))
            check('logged: every hit and every change', (len(log['runs']), len(log['runs'][0]['hits']),
                                                         sorted(c['record_id'] for c in log['runs'][0]['changes'])),
                  (1, 7, sorted([pid('b1', 1), pid('b1', 3), pid('b2', 2), pid('b2', 3)])))
            text = rr.text(rs, root, AS_OF)
            has('the report shows the rejection', text, 'rejected in Attio (hook_status draft -> rejected)')
            has('and the log', text, f"Rejection log: `{rec['log']}`")
            writes.clear()
            rec = rd.reject_rule_breakers(rs, root, as_of=AS_OF)
            check('a re-run writes nothing (already rejected)', (writes, rec['status']), ([], 'done'))
            check('the log keeps both runs (never truncated)', len(json.load(open(os.path.join(root, rec['log'])))['runs']), 2)
            # dispatch --apply: a failed rejection is retried, and refuses while it fails
            rs.pop('rule_rejects')

            def boom(root_, dry_run):
                raise RuntimeError('ATTIO_API_KEY is not set')
            rd.attio_client = boom
            rc, out = quiet(rd.dispatch, rs, save, ['b1', 'b2'], True, ok_line('b1', 'b2'), root)
            check('rejection failing: dispatch refused before anything ran', (rc, 'REFUSED: the hard rule-breakers' in out,
                                                                               scripts.calls), (1, True, []))
            check('the failure recorded', rs['rule_rejects']['status'], 'failed')
            rd.attio_client = lambda root_, dry_run: RuleAttio(status, dry_run, writes)
            rc, out = quiet(rd.dispatch, rs, save, ['b1', 'b2'], True, ok_line('b1', 'b2'), root)
            has('retried, then dispatch goes on', out, 'hard rule-breakers: 7 found, 4 with a draft')
            check('rejection done before the approvals', rs['rule_rejects']['status'], 'done')
        finally:
            rd.attio_client = real


TESTS = [test_report_fake_round, test_hook_magnet_section_with_live_h2_and_a_fake_email1_tables,
         test_hook_magnet_section_with_the_real_email1_tables_when_present,
         test_f96_listing_hook_follows_its_pairs_window, test_f96_window_comes_from_the_sheet_config,
         test_f96_email1_holds_are_read_and_never_the_70_day_rule,
        test_subagent_exa_spend, test_subagent_exa_per_round_file_and_jobs, test_exa_window_ends_with_the_round,
         test_prepull_bill_counted_once_at_round_level, test_exa_log_dates_no_created_is_empty,
         test_prepare_rerun_minutes, test_bank_rows_not_attributable, test_real_b1_read_only, test_gate_checks_one_at_a_time,
         test_approval_refusals, test_not_in_review_refusal, test_gate_stop_holds_later_batches,
         test_apply_then_resume_is_idempotent, test_missing_dispatch_report_stops, test_adopt_report_of_lost_run,
         test_resume_after_kill_inside_dispatch,
         test_dry_mode_previews_only, test_dispatch_lock_refuses_second, test_writeback,
         test_log_sync_is_detached, test_sync_failure_never_fails_dispatch, test_writeback_never_writes_e, test_writeback_verify_mismatch_exits_1,
         test_writeback_falls_back_before_setup, test_parity_report_blocks, test_reject_rule_breakers]


def main() -> int:
    real_run, real_batch, real_spawn = rd.run, rd._BATCH, rd.spawn
    real_lock = os.environ.get('DISPATCH_LOCK_PATH')
    with tempfile.TemporaryDirectory() as tmp:
        os.environ['DISPATCH_LOCK_PATH'] = os.path.join(tmp, 'dispatch.flock')
        try:
            for t in TESTS:
                t()
        finally:
            rd.run, rd._BATCH, rd.spawn = real_run, real_batch, real_spawn
            if real_lock is None:
                os.environ.pop('DISPATCH_LOCK_PATH', None)
            else:
                os.environ['DISPATCH_LOCK_PATH'] = real_lock
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print(f'all {len(TESTS)} round report + dispatch tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
