"""
Tests for the sales email 1 writer stage (email1.py, WV-1; PRD F8.8, F11,
F13.11, F22.12). Fixtures in fixtures/email1/: a final plan whose picks hit
every prepare-time stop, a listing facts file, a hiring facts file and one
writer response. The outreach copy config is always built by the builder
(`tools/ingest/fixtures/outreach_copy/builder.py` -> build -> dumps -> a tmp
file), never hand-written.

    python3 -m tools.research.test_email1

No network (sockets are patched to raise; Attio is a fake that counts its
reads). No writes outside tempfile.TemporaryDirectory().
"""
from __future__ import annotations

import copy
import io
import json
import os
import socket
import sys
import tempfile
from contextlib import contextmanager, redirect_stdout

from ..ingest import outreach_copy as oc
from ..ingest.fixtures.outreach_copy import builder
from . import email1
from .reasons import FLAGS, REASONS

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
FIX = os.path.join(HERE, 'fixtures', 'email1')
PLAN = os.path.join(FIX, 'plan.json')
TODAY = '2026-10-26'
BATCH = 'loop-oct26-b1'
FAILURES: list[str] = []
WRITTEN = ['p-atrium-l4', 'p-atrium-l3', 'p-blue-l2', 'p-oak-l1', 'p-hire-l3']
NAMES = {'acc-atrium': 'Atrium Management Company', 'acc-blue': 'Blue Hill Property Management LLC',
         'acc-oak': 'Oak Rentals Inc', 'acc-hire': 'Harbor Homes Realty',
         'acc-canary': 'Nairon E2E Canary', 'acc-blank': ''}


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


@contextmanager
def no_network():
    def boom(*a, **k):
        raise AssertionError('network call attempted')
    saved = (socket.socket.connect, socket.create_connection)
    socket.socket.connect = boom
    socket.create_connection = boom
    cwd = os.getcwd()
    os.chdir(REPO)  # the plan's facts_paths are repo-relative, like a real final plan
    try:
        yield
    finally:
        os.chdir(cwd)
        socket.socket.connect, socket.create_connection = saved


class FakeAttio:
    """`by_ids` only, counting calls; a company with a blank name has no
    name value, the way Attio returns it."""

    def __init__(self, names: dict | None = None, fail: bool = False):
        self.names = NAMES if names is None else names
        self.calls: list[tuple[str, list]] = []
        self.fail = fail

    def by_ids(self, obj: str, ids) -> dict:
        self.calls.append((obj, list(ids)))
        if self.fail:
            raise RuntimeError('ATTIO_API_KEY is not set')
        return {i: {'values': {'name': [{'value': self.names[i]}] if self.names[i] else []}}
                for i in ids if i in self.names}


def config(tmp: str, sheet=None, name: str = 'oc.yaml') -> str:
    """builder -> build -> dumps -> a tmp YAML (stage 1/2 TEST set by default)."""
    sheet = sheet or builder.test_set_stage_1_2()
    cfg, problems = oc.build(sheet.raw(), '2026-10-26T00:00:00Z')
    errors = [str(p) for p in problems if p.severity == 'error']
    if cfg is None or errors:
        raise AssertionError(f'test config does not build: {errors}')
    path = os.path.join(tmp, name)
    with open(path, 'w') as f:
        f.write(oc.dumps(cfg))
    return path


def flip(sheet, hook_id: str, status: str):
    """Set one hook's Status in a builder sheet (the swap_to_stage_3 way)."""
    for i, entry in enumerate(sheet._hooks):
        if entry[0] == 'row' and entry[2][0] == hook_id:
            row = list(entry[2])
            row[4] = status
            sheet._hooks[i] = ('row', entry[1], row)
    return sheet


def plan_file(tmp: str, mutate=None, name: str = 'plan.json') -> str:
    with open(PLAN) as f:
        plan = json.load(f)
    if mutate:
        mutate(plan)
    path = os.path.join(tmp, name)
    with open(path, 'w') as f:
        json.dump(plan, f)
    return path


def prep(tmp: str, plan: str = PLAN, **kw) -> dict:
    kw.setdefault('batch', BATCH)
    if 'config_path' not in kw:  # never setdefault(config(...)): it would rewrite oc.yaml first
        kw['config_path'] = config(tmp, name='default-oc.yaml')
    kw.setdefault('today', TODAY)
    kw.setdefault('attio', FakeAttio())
    return email1.prepare(plan, root=tmp, **kw)


def stage_of(report: dict, name: str = email1.STAGE) -> dict:
    return next(s for s in report['stages'] if s['name'] == name)


def stops(report: dict, name: str = email1.STAGE) -> dict[str, str]:
    return {s['id']: s['reason'] for s in stage_of(report, name)['stopped']}


def flag_pairs(report: dict, name: str = email1.STAGE) -> list[tuple[str, str]]:
    return [(f['id'], f['reason']) for f in stage_of(report, name)['flags']]


def prompt_text(res: dict, n: int = 1) -> str:
    with open(res['prompts'][n - 1]) as f:
        return f.read()


def block(text: str, rid: str) -> str:
    start = text.index(f'### {rid}\n')
    end = text.find('\n### ', start + 1)
    return text[start:end if end != -1 else len(text)]


# ------------------------------------------------------------------ prepare

def test_prepare_stops() -> None:
    """Each prepare-time stop, the ledger balances, the pass list."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        check('PREP no error', res['error'], None)
        check('PREP stops', stops(res['report']), {
            'p-oak-l1@row-6': 'email1:duplicate', 'row-7': 'email1:bad_input',
            'p-li': 'email1:not_email', 'p-noemail': 'email1:no_email',
            'p-tried': 'email1:no_pair_fits', 'p-blank-co': 'email1:config_copy',
            'p-nocamp': 'email1:bad_input'})
        st = stage_of(res['report'])
        check('PREP arrivals: magnet picks only (the podcast pick never arrives)', st['arrived'], 12)
        check('PREP passed', st['passed'], 5)
        check('PREP balanced', res['report']['balanced'], True)
        state = res['run'].load()
        check('PREP people in plan order', list(state['people']), WRITTEN)
        check('PREP one prompt', [os.path.basename(p) for p in res['prompts']], ['email1-01.md'])
        check('PREP every code is in the vocabulary',
              set(stops(res['report']).values()) <= REASONS['email1'], True)
        check('PREP pair_partial: the hiring-only firm was never listing-researched',
              ('p-hire-l3', 'email1:pair_partial') in flag_pairs(res['report']), True)
        check('PREP status prompted', {p['status'] for p in state['people'].values()}, {'prompted'})
        out, code = email1.render(res, 'prepare')
        lines = out.splitlines()
        check('PREP prints run then the prompt path', (lines[0].startswith('run '), lines[1].endswith('email1-01.md')),
              (True, True))
        check('PREP exit 0', code, 0)


def test_prepare_inputs() -> None:
    """F11.9, F11.10, F8.8: company names read once, campaign id and name,
    --batch required, facts only from the plan's facts_paths."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        fake = FakeAttio()
        res = prep(tmp, attio=fake)
        state = res['run'].load()
        check('F11.9 one by_ids call for the whole cohort', len(fake.calls), 1)
        check('F11.9 the call reads companies', fake.calls[0][0], 'companies')
        p = state['people']['p-atrium-l4']
        check('F11.9 company_full and company_short', (p['company_full'], p['company_short']),
              ('Atrium Management Company', 'Atrium'))
        check('F11.9 campaign_id = campaign_ids[0]', p['campaign_id'], 'cmp-l4')
        check('F11.9 campaign_name from the allocation row on campaign_row', p['campaign_name'],
              'sales/Leasing/L4/C-suite/11-250/magnet')
        check('F11.9 empty campaign_ids stops bad_input', stops(res['report'])['p-nocamp'], 'email1:bad_input')
        check('F11.10 top-level batch is the flag, a string', state['batch'], BATCH)
        check('F11.10 people carry prompt_n, never batch',
              ({'prompt_n' in x for x in state['people'].values()},
               {'batch' in x for x in state['people'].values()}), ({True}, {False}))
        text = prompt_text(res)
        check('F11.10 writer schema has prompt_n and no batch key',
              ('"prompt_n": 1' in text, '"batch"' in text), (True, False))
        check('F11.10 header says prompt n of N', '· prompt 1 of 1 · run ' in text, True)

        res = prep(tmp, batch=None)
        check('F11.10 no --batch: every arrival stops bad_input',
              set(stops(res['report']).values()), {'email1:bad_input'})
        check('F11.10 no --batch: no prompt', res['prompts'], [])
        check('F11.10 no --batch: still balanced', res['report']['balanced'], True)
        out, code = email1.render(res, 'prepare')
        check('F11.10 no --batch: 0 prompts written, exit 1', ('0 prompts written' in out, code), (True, 1))

        stray = os.path.join(tmp, 'stray-facts.json')
        with open(os.path.join(FIX, 'facts.json')) as src, open(stray, 'w') as dst:
            dst.write(src.read())
        res = prep(tmp, facts=[stray])
        check('F8.8 a --facts file outside facts_paths stops bad_input',
              set(stops(res['report']).values()), {'email1:bad_input'})
        check('F8.8 the detail names it', 'not in the final plan' in
              stage_of(res['report'])['stopped'][0]['detail'], True)
        res = prep(tmp, facts=['tools/research/fixtures/email1/facts.json'])
        check('F8.8 a --facts file inside facts_paths is fine', len(res['run'].load()['people']), 5)

        no_hiring = plan_file(tmp, lambda pl: pl.update(facts_paths=pl['facts_paths'][:1]), 'nohire.json')
        res = prep(tmp, plan=no_hiring, config_path=config(tmp, builder.swap_to_stage_3(
            builder.test_set_stage_1_2()), 's3.yaml'))
        check('F8.8 hiring facts absent from facts_paths: hiring pairs unknown',
              ('p-hire-l3', 'email1:pair_partial') in flag_pairs(res['report']), True)

        res = prep(tmp, config_path=os.path.join(tmp, 'absent.yaml'))
        check('a missing config stops everyone bad_input',
              set(stops(res['report']).values()), {'email1:bad_input'})
        res = prep(tmp, attio=FakeAttio(fail=True))
        check('unreadable company names stop everyone left bad_input',
              stops(res['report'])['p-atrium-l4'], 'email1:bad_input')
        check('unreadable company names: balanced', res['report']['balanced'], True)


def set_cell(sheet, which: str, row_id: str, idx: int, value: str):
    """One cell of a builder row ('_hooks' or '_magnets')."""
    rows = getattr(sheet, which)
    for i, entry in enumerate(rows):
        if entry[0] == 'row' and entry[2][0] == row_id:
            row = list(entry[2])
            row[idx] = value
            rows[i] = ('row', entry[1], row)
    return sheet


def test_prompt() -> None:
    """F11.2: the skills line, the email exactly as it will arrive, the short
    firm name, the magnet line once and word for word."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        text = prompt_text(res)
        state = res['run'].load()
        first = text.splitlines()[0]
        check('F11.2 first line names the repo human-copy skill',
              '.claude/skills/human-copy/SKILL.md' in first, True)
        check('F11.2 first line names the contract doc', oc.CONTRACT_DOC in first, True)
        check('F11.2 never ~/.claude', '~/.claude' in text, False)
        check('F11.2 header', f'# Sales email 1 · hook lines · prompt 1 of 1 · run {res["run"].run_id} · '
              f'config {state["config_version"]}' in text, True)
        for rid in WRITTEN:
            p = state['people'][rid]
            b = block(text, rid)
            check(f'F11.2 {rid} Subject line filled', f"> Subject: {p['subject_1']}" in b, True)
            check(f'F11.2 {rid} greeting kept', '> Hi {{first_name}},' in b, True)
            check(f'F11.2 {rid} hook slot right before the magnet line',
                  f"> {{{{hook}}}} {p['magnet_line']}" in b, True)
            check(f'F11.2 {rid} magnet line once, verbatim', b.count(p['magnet_line']), 1)
            check(f'F11.2 {rid} no {{{{company}}}} left', '{{company}}' in b, False)
        check('Atrium appears', 'Atrium' in text, True)
        lines = [ln for ln in text.splitlines() if 'Atrium Management Company' in ln]
        check('the full name only in the never-write notes',
              lines, ['- firm: Atrium (never write the full name "Atrium Management Company")'] * 2)
        check('count assertion', 'your people array must have exactly 5 entries' in text, True)
        check('response path', f"Write the JSON to: {res['run'].response_path('email1', 1)}" in text, True)
        check('the hold rule', 'set "hold" to the reason and leave "hook_line" empty' in text, True)
        b = block(text, 'p-atrium-l4')
        check('the listing facts with evidence and source',
              ('- listing_name: 1420 Maple Ave · evidence:' in b, 'source: https://www.zillow.com' in b),
              (True, True))
        check('the example is marked an illustration', 'example (an illustration only, never copy it)' in b, True)
        check('the magnet is marked word for word', 'sent word for word' in b, True)
        check('a no-signal hook shows no facts',
              'signal facts: none' in block(text, 'p-atrium-l3'), True)
        with tempfile.TemporaryDirectory() as t2:
            small = prep(t2, batch_size=2)
            check('chunks of batch_size', [os.path.basename(p) for p in small['prompts']],
                  ['email1-01.md', 'email1-02.md', 'email1-03.md'])
            check('prompt n of N', '· prompt 2 of 3 ·' in prompt_text(small, 2), True)


def test_fill_split() -> None:
    """F13.11: prepare fills {{company}} (short) and {{listing_name}}, keeps
    every {{first_name}}."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        sheet = builder.test_set_stage_1_2()
        set_cell(sheet, '_hooks', 'H91', 2, '{{company}} leasing')
        set_cell(sheet, '_hooks', 'H90', 2, '{{first_name}}, quick one')
        set_cell(sheet, '_magnets', '90', 4, '{{first_name}}, I can send you a short walkthrough of how it '
                 'works for {{company}}. Just say yes and I will send the link.')
        res = prep(tmp, config_path=config(tmp, sheet))
        state = res['run'].load()['people']
        p = state['p-atrium-l4']
        check('F13.11 {{company}} leasing -> Atrium leasing', (p['hook_id'], p['subject_1']),
              ('H91', 'Atrium leasing'))
        h90 = [x for x in state.values() if x['hook_id'] == 'H90']
        check('F13.11 {{first_name}} kept in the subject', {x['subject_1'] for x in h90},
              {'{{first_name}}, quick one'})
        m90 = [x for x in state.values() if x['magnet_id'] == '90']
        check('F13.11 {{first_name}} kept, company filled in the magnet line',
              all(x['magnet_line'].startswith('{{first_name}}, I can send') and
                  f"works for {x['company_short']}." in x['magnet_line'] for x in m90), True)
        check('F13.11 the prompt shows {{first_name}} kept',
              '{{first_name}}, I can send you' in prompt_text(res), True)
        check('frame: greeting and hook slot kept, magnet filled',
              p['frame'], 'Hi {{first_name}},\n\n{{hook}} ' + p['magnet_line'] + '\n\nBest,\nLuka')

        sheet = builder.test_set_stage_1_2()
        set_cell(sheet, '_magnets', '91', 4, 'I can check the leasing line for {{listing_name}} and send '
                 'you a short write-up within 5 days. Just say yes and I will send it over.')
        set_cell(sheet, '_magnets', '91', 5, '{{first_name}}, still happy to check the line for {{listing_name}} '
                 'whenever you want it.')
        res = prep(tmp, config_path=config(tmp, sheet, 'ln.yaml'))
        people = res['run'].load()['people']
        m91 = [x for x in people.values() if x['magnet_id'] == '91']
        check('F13.11 a listing magnet: listing name filled, kept in values for emails 2-3',
              [(x['record_id'], '{{listing_name}}' in x['magnet_line'], x['values']) for x in m91],
              [(x['record_id'], False, {'listing_name': x['listing_name']}) for x in m91])
        check('a listing magnet only goes where a listing name is known',
              all(x['listing_name'] for x in m91) and bool(m91), True)


def _canary(rid: str, row: int, pin: str, email: str | None = None, account: str = 'acc-canary') -> dict:
    lvl = {30: 'L4', 31: 'L3'}[row]
    return {'record_id': rid, 'account_id': account, 'name': f'Canary {rid}',
            'email': email or f'lukaeric+e2e-{rid}@naironapp.com', 'level': lvl, 'persona': 'C-suite',
            'lane': 'sales', 'channel': 'Email', 'campaign_row': row,
            'campaign_ids': ['cmp-l4' if row == 30 else 'cmp-l3'], 'use_case': 'magnet',
            'needs_contact': False, 'company_domain': 'naironapp.com', 'job_title': 'Owner',
            'pin_pair': pin}


def test_pin_pair() -> None:
    """F22.12: a pin is honoured only for a canary under an e2e- batch, and
    only when it is among the person's fitting pairs."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        def canaries(plan):
            plan['picks'] = [_canary('c1', 30, 'H90x90'), _canary('c2', 30, 'H90x91'),
                             _canary('c3', 30, 'H91x90'), _canary('c4', 30, 'H92x90'),
                             _canary('real', 30, 'H91x91', email='david@atriummgmt.com',
                                     account='acc-atrium')]
        path = plan_file(tmp, canaries, 'canary.json')
        res = prep(tmp, plan=path, batch='e2e-s2-canary')
        people = res['run'].load()['people']
        check('F22.12 3 pairs at one level across 2 hooks, one canary firm: all 3 produced',
              [(r, people[r]['hook_id'], people[r]['magnet_id'], people[r]['pinned']) for r in ('c1', 'c2', 'c3')],
              [('c1', 'H90', '90', True), ('c2', 'H90', '91', True), ('c3', 'H91', '90', True)])
        check('F22.12 a pin outside the fit stops no_pair_fits', stops(res['report']).get('c4'),
              'email1:no_pair_fits')
        check('F22.12 a pin on a real person is ignored', (people['real']['pinned'], 'real' in people),
              (False, True))
        res = prep(tmp, plan=path, batch='loop-oct26-b1')
        people = res['run'].load()['people']
        check('F22.12 a pin under a non-e2e batch is ignored',
              ({people[r]['pinned'] for r in people}, 'c4' in people), ({False}, True))
