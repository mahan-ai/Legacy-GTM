"""
Tests for the sales email 1 writer stage (email1.py, WV-1; PRD F8.8, F11,
F13.11, F22.12), near-verbatim since Luka's 2026-10-28 ruling: email 1 is
the hook's Example plus the magnet's Copy, changed only for facts, grammar or
logic, every change listed. Fixtures in fixtures/email1/: a final plan whose
picks hit every prepare-time stop, a listing facts file, a hiring facts file
and one writer response. The outreach copy config is always built by the
builder (`tools/ingest/fixtures/outreach_copy/builder.py` -> build), then
Luka's 2026-10-28 texts (multi-paragraph, which the builder's single-line
cells can't hold yet) and the paragraph frame are set on it and the version
recomputed, then dumps -> a tmp file; never hand-written YAML.

    python3 -m tools.research.test_email1

No network (sockets are patched to raise; Attio is a fake that counts its
reads). No writes outside tempfile.TemporaryDirectory().
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import socket
import sys
import tempfile
from contextlib import contextmanager, redirect_stdout
from dataclasses import replace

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

# The wave-4a frame (W1i, integrated): hook and magnet as separate
# paragraphs. Tests set it on the built config so email1 is proven to read
# the cfg, never the constant; test_prepare_texts pins that the two agree.
FRAME = 'Hi {{first_name}},\n\n{{hook}}\n\n{{magnet}}\n\nBest,\nLuka'
OLD_FRAME = 'Hi {{first_name}},\n\n{{hook}} {{magnet}}\n\nBest,\nLuka'
# Luka's texts, 2026-10-28 (decisions.md): H90 Direct, H91 Slow listing,
# H92 Direct hiring, M92 Direct pitch + video. Typos are his, on purpose:
# the writer fixes them as grammar.
H90_EXAMPLE = "I'll be honest, this is a cold email."
H91_EXAMPLE = 'Your townhome at Willow Creek has been up since mid September.'
H92_EXAMPLE = ("I'll be honest, this is a cold email.\n\nI saw Pure is hiring a leasing agent.\n\n"
               'Most of our clients tend come to use when looking to hire.')
M92_COPY = ("That's why I take responsibility for your leasing your listings with my team of property "
            "managers and our proprietary AI. If we don't make you money, we don't get paid.\n\n"
            'I can share a video of how it works if you are interested.')
M91_COPY = ("I can call {{company}}'s leasing line at 8pm as a renter and write down exactly what happens.\n\n"
            'I can send you what I hear within 5 days if you are interested.')
LUKA_TEXTS = {('hook', 'H90'): {'example': H90_EXAMPLE}, ('hook', 'H91'): {'example': H91_EXAMPLE},
              ('hook', 'H92'): {'example': H92_EXAMPLE}, ('magnet', '91'): {'copy': M91_COPY},
              ('magnet', '92'): {'copy': M92_COPY}}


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


def as_m92(sheet):
    """The builder's TEST magnet 90 becomes M92 `TEST · Direct pitch + video`
    (Luka 2026-10-28): its row id, its matrix column and its ticks."""
    for i, entry in enumerate(sheet._magnets):
        if entry[0] == 'row' and entry[2][0] == '90':
            row = list(entry[2])
            row[0], row[1] = '92', 'TEST · Direct pitch + video'
            sheet._magnets[i] = ('row', entry[1], row)
    sheet._matrix_cols = [(a, '92' if m == '90' else m, 'TEST · Direct pitch + video' if m == '90' else n)
                          for a, m, n in sheet._matrix_cols]
    for i, entry in enumerate(sheet._matrix_hooks):
        if entry[0] == 'row' and '90' in entry[4]:
            ticks = {('92' if k == '90' else k): v for k, v in entry[4].items()}
            sheet._matrix_hooks[i] = entry[:4] + (ticks,)
    return sheet


def luka_sheet():
    """The stage-1/2 TEST set with M92 in place of magnet 90."""
    return as_m92(builder.test_set_stage_1_2())


def with_texts(cfg, texts: dict, frame: str):
    """Luka's texts and the frame on a built config, version recomputed the
    way `loads` recomputes it (from the file's own content and frame)."""
    hooks, magnets = dict(cfg.hooks), dict(cfg.magnets)
    for (kind, rid), fields in texts.items():
        if kind == 'hook' and rid in hooks:
            hooks[rid] = replace(hooks[rid], **fields)
        if kind == 'magnet' and rid in magnets:
            m = replace(magnets[rid], **fields)
            found = {x for t in (m.copy, m.email_2, m.email_3) for x in oc.placeholders(t)}
            magnets[rid] = replace(m, placeholders=tuple(sorted(found)))
    canon = oc._version_canon(hooks, magnets, cfg.assets, cfg.ticks, frame)
    return replace(cfg, hooks=hooks, magnets=magnets, email_1_frame=frame,
                   version='oc-' + hashlib.sha256(canon.encode()).hexdigest()[:10])


def config(tmp: str, sheet=None, name: str = 'oc.yaml', texts=None, frame: str = FRAME) -> str:
    """builder -> build -> Luka's texts + the frame -> dumps -> a tmp YAML
    (the stage-1/2 TEST set with M92 by default)."""
    sheet = sheet or luka_sheet()
    cfg, problems = oc.build(sheet.raw(), '2026-10-26T00:00:00Z')
    errors = [str(p) for p in problems if p.severity == 'error']
    if cfg is None or errors:
        raise AssertionError(f'test config does not build: {errors}')
    cfg = with_texts(cfg, LUKA_TEXTS if texts is None else texts, frame)
    path = os.path.join(tmp, name)
    with open(path, 'w') as f:
        f.write(oc.dumps(cfg))
    oc.load(path)  # the file loads (version recomputes) or the test fails loudly here
    return path


def flip(sheet, hook_id: str, status: str):
    """Set one hook's Status in a builder sheet (the swap_to_stage_3 way)."""
    for i, entry in enumerate(sheet._hooks):
        if entry[0] == 'row' and entry[2][0] == hook_id:
            row = list(entry[2])
            row[4] = status
            sheet._hooks[i] = ('row', entry[1], row)
    return sheet


def set_cell(sheet, which: str, row_id: str, idx: int, value: str):
    """One cell of a builder row ('_hooks' or '_magnets')."""
    rows = getattr(sheet, which)
    for i, entry in enumerate(rows):
        if entry[0] == 'row' and entry[2][0] == row_id:
            row = list(entry[2])
            row[idx] = value
            rows[i] = ('row', entry[1], row)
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


def details(report: dict, name: str = email1.STAGE) -> dict[str, tuple[str, str]]:
    return {s['id']: (s['reason'], s['detail']) for s in stage_of(report, name)['stopped']}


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
        check('PREP the pairs (p-atrium-l4 and p-hire-l3 already tried 91)',
              {r: f"{p['hook_id']}x{p['magnet_id']}" for r, p in state['people'].items()},
              {'p-atrium-l4': 'H91x92', 'p-atrium-l3': 'H90x91', 'p-blue-l2': 'H90x91',
               'p-oak-l1': 'H90x91', 'p-hire-l3': 'H90x92'})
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


def test_prepare_texts() -> None:
    """The diff base: the hook's Example and the magnet's Copy as typed in
    the sheet (paragraph breaks kept, company filled); the frame read from
    the config; a hook with no Example stops config_copy."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        state = prep(tmp)['run'].load()['people']
        p = state['p-atrium-l4']
        check('TXT hook_example is the sheet Example', p['hook_example'], H91_EXAMPLE)
        check('TXT magnet_copy is the sheet Copy, paragraph break kept', p['magnet_copy'], M92_COPY)
        check('TXT the current slots start as the sheet text', (p['hook_line'], p['magnet_line']), ('', M92_COPY))
        check('TXT email_1_frame is the config frame', p['email_1_frame'], FRAME)
        check('TXT frame: magnet filled, {{hook}} kept', p['frame'],
              'Hi {{first_name}},\n\n{{hook}}\n\n' + M92_COPY + '\n\nBest,\nLuka')
        check('TXT changes start empty', p['changes'], [])
        q = state['p-blue-l2']
        check('TXT {{company}} filled with the short name in the Copy', q['magnet_copy'],
              M91_COPY.replace('{{company}}', 'Blue Hill'))

        res = prep(tmp, config_path=config(tmp, name='old-frame.yaml', frame=OLD_FRAME))
        p = res['run'].load()['people']['p-atrium-l4']
        check('TXT the frame is read from the config, never hard-coded', p['email_1_frame'], OLD_FRAME)

        # Integrated (W1i + W3j): the frame these tests set is the code's,
        # and a config built from the sheet carries it, with no override.
        check("TXT the tests' FRAME is the code's EMAIL_1_FRAME", FRAME, oc.EMAIL_1_FRAME)
        built, _problems = oc.build(luka_sheet().raw(), '2026-10-26T00:00:00Z')
        check('TXT a config built from the sheet carries that frame', getattr(built, 'email_1_frame', None), FRAME)

        res = prep(tmp, config_path=config(tmp, name='no-example.yaml',
                                           texts={**LUKA_TEXTS, ('hook', 'H90'): {'example': ''}}))
        got = details(res['report'])
        check('TXT a hook with no Example stops config_copy',
              {r: got[r][0] for r in ('p-atrium-l3', 'p-blue-l2', 'p-oak-l1', 'p-hire-l3')},
              {r: 'email1:config_copy' for r in ('p-atrium-l3', 'p-blue-l2', 'p-oak-l1', 'p-hire-l3')})
        check('TXT the detail names the hook', 'hook H90 has no Example' in got['p-oak-l1'][1], True)
        check('TXT no Example: still balanced', res['report']['balanced'], True)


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
        # p-atrium-l4 carries 2 campaign ids and p-blue-l2 carries 3: the first one wins
        check('F11.9 campaign_id = campaign_ids[0], never a later id',
              {r: x['campaign_id'] for r, x in state['people'].items()},
              {'p-atrium-l4': 'cmp-l4', 'p-atrium-l3': 'cmp-l3', 'p-blue-l2': 'cmp-l2',
               'p-oak-l1': 'cmp-l1', 'p-hire-l3': 'cmp-l3'})
        # the five people sit on allocation rows 30, 31, 32, 33 and 31: each gets its own row's name
        check('F11.9 campaign_name from each person\'s own allocation row (campaign_row)',
              {r: x['campaign_name'] for r, x in state['people'].items()},
              {'p-atrium-l4': 'sales/Leasing/L4/C-suite/11-250/magnet',
               'p-atrium-l3': 'sales/Leasing/L3/Head/11-250/magnet',
               'p-blue-l2': 'sales/Leasing/L2/Manager/11-250/magnet',
               'p-oak-l1': 'sales/Leasing/L1/Agent/11-250/magnet',
               'p-hire-l3': 'sales/Leasing/L3/Head/11-250/magnet'})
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
        res = prep(tmp, plan=no_hiring, config_path=config(tmp, builder.swap_to_stage_3(luka_sheet()), 's3.yaml'))
        check('F8.8 hiring facts absent from facts_paths: hiring pairs unknown',
              ('p-hire-l3', 'email1:pair_partial') in flag_pairs(res['report']), True)

        res = prep(tmp, config_path=os.path.join(tmp, 'absent.yaml'))
        check('a missing config stops everyone bad_input',
              set(stops(res['report']).values()), {'email1:bad_input'})
        res = prep(tmp, attio=FakeAttio(fail=True))
        check('unreadable company names stop everyone left bad_input',
              stops(res['report'])['p-atrium-l4'], 'email1:bad_input')
        check('unreadable company names: balanced', res['report']['balanced'], True)


def test_prompt() -> None:
    """F11.2: the skills line, Luka's rule and the three reasons, each
    person's sheet texts quoted exactly, the email before any change, the
    short firm name, the schema with hook_text, magnet_text and changes."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        text = prompt_text(res)
        state = res['run'].load()
        first = text.splitlines()[0]
        check('F11.2 first line names the repo human-copy skill',
              '.claude/skills/human-copy/SKILL.md' in first, True)
        check('F11.2 first line names the contract doc', oc.CONTRACT_DOC in first, True)
        check('F11.2 never ~/.claude', '~/.claude' in text, False)
        check('F11.2 header', f'# Sales email 1 · writer · prompt 1 of 1 · run {res["run"].run_id} · '
              f'config {state["config_version"]}' in text, True)
        for needle in ("I don't want it to change much about the example unless there is a grammatical or "
                       'logical reason to change it.', 'Change a word ONLY for one of these three reasons',
                       '- facts:', '- grammar:', '- logic:', '"for your leasing your listings" -> '
                       '"for leasing your listings"', '"That\'s why" after a hook that gives no reason',
                       '"property managers" -> "leasing agents"', 'Keep every paragraph break exactly',
                       'List EVERY change in "changes"', 'a changed word no listed change covers'):
            check(f'WT task says {needle[:40]!r}', needle in text, True)
        for rid in WRITTEN:
            p = state['people'][rid]
            b = block(text, rid)
            check(f'F11.2 {rid} Subject line filled', f"> Subject: {p['subject_1']}" in b, True)
            check(f'F11.2 {rid} greeting kept', '> Hi {{first_name}},' in b, True)
            check(f'F11.2 {rid} the Example quoted', quote_of(p['hook_example']) in b, True)
            check(f'F11.2 {rid} the Copy quoted line for line', quote_of(p['magnet_copy']) in b, True)
            check(f'F11.2 {rid} the email before any change, paragraphs as typed',
                  quote_of(email1.assemble(p, p['hook_example'], p['magnet_copy'])) in b, True)
            check(f'F11.2 {rid} no {{{{company}}}} left', '{{company}}' in b, False)
        b = block(text, 'p-atrium-l4')
        check('the M92 paragraph break is in the quote', '> If we don\'t make you money' not in b and
              "we don't get paid.\n>\n> I can share a video" in b, True)
        lines = [ln for ln in text.splitlines() if 'Atrium Management Company' in ln]
        check('the full name only in the never-write notes',
              lines, ['- firm: Atrium (never write the full name "Atrium Management Company")'] * 2)
        check('count assertion', 'your people array must have exactly 5 entries' in text, True)
        check('response path', f"Write the JSON to: {res['run'].response_path('email1', 1)}" in text, True)
        check('the hold rule', 'set "hold" to the reason and leave both texts empty' in text, True)
        check('the schema', ('"hook_text": ""' in text, '"magnet_text": ""' in text,
                             '"changes": [{"from": "", "to": "", "reason": "facts", "why": ""}]' in text),
              (True, True, True))
        check('the listing facts with evidence and source',
              ('- listing_name: Willow Creek · evidence:' in b, 'source: https://www.zillow.com' in b), (True, True))
        check('a no-signal hook shows no facts', 'signal facts: none' in block(text, 'p-atrium-l3'), True)
        with tempfile.TemporaryDirectory() as t2:
            # H92 (hiring) the only Live hook p-hire-l3 fits: the writer sees the hiring set minus hiring_posted
            sheet = flip(builder.swap_to_stage_3(luka_sheet()), 'H93', 'Idea')
            hire = prep(t2, config_path=config(t2, sheet, 's3-hiring.yaml'))
            p = hire['run'].load()['people']['p-hire-l3']
            b = block(prompt_text(hire), 'p-hire-l3')
            check('CONTEXT 3.5 the hiring hook is the one written', (p['hook_id'], p['magnet_id']), ('H92', '92'))
            check("H92's three paragraphs are the Example", p['hook_example'], H92_EXAMPLE)
            check('CONTEXT 3.5 hiring_posted never reaches the writer',
                  (sorted(p['facts']), 'hiring_posted' in b, '2026-10-20' in b),
                  (['hiring_board', 'hiring_category', 'hiring_city', 'hiring_title'], False, False))
            check('CONTEXT 3.5 the posted date adds no allowed number', p['allowed_numbers'], [])
        with tempfile.TemporaryDirectory() as t2:
            # an older hiring pass, still alive, same title, other evidence, listed LAST in facts_paths:
            # the writer sees the winning (newest) pass's evidence and source, never the older one's
            with open(os.path.join(FIX, 'hiring.json')) as f:
                old = json.load(f)
            old['run_id'] = '2026-10-24-email1-fixture-hiring-older'
            old['facts'] = [{**r, 'found_at': '2026-10-24',
                             'evidence': f"older pass, 2 openings ({r['name']})",
                             'source_url': r['source_url'] and 'https://www.indeed.com/viewjob?jk=harbor-old'}
                            for r in old['facts'] if r['account_id'] == 'acc-hire']
            old_path = os.path.join(t2, 'hiring-older.json')
            with open(old_path, 'w') as f:
                json.dump(old, f)
            plan2 = plan_file(t2, lambda pl: pl['facts_paths'].append(old_path))
            sheet = flip(builder.swap_to_stage_3(luka_sheet()), 'H93', 'Idea')
            two = prep(t2, plan2, config_path=config(t2, sheet, 's3-hiring.yaml'))
            p = two['run'].load()['people']['p-hire-l3']
            b = block(prompt_text(two), 'p-hire-l3')
            check('F10.8 two hiring passes: the title row is the newest pass (evidence, source)',
                  (p['facts']['hiring_title']['evidence'], p['facts']['hiring_title']['source_url']),
                  ('Indeed post, Tampa', 'https://www.indeed.com/viewjob?jk=harbor-leasing-agent'))
            check('F10.8 two hiring passes: every shown row is from the newest pass',
                  sorted({r['found_at'] for r in p['facts'].values()}), ['2026-10-26'])
            check('F10.8 two hiring passes: the older evidence never reaches the writer',
                  ('older pass' in b, 'harbor-old' in b), (False, False))
            check('F10.8 two hiring passes: no allowed number from the older evidence',
                  p['allowed_numbers'], [])
        with tempfile.TemporaryDirectory() as t2:
            small = prep(t2, batch_size=2)
            check('chunks of batch_size', [os.path.basename(p) for p in small['prompts']],
                  ['email1-01.md', 'email1-02.md', 'email1-03.md'])
            check('prompt n of N', '· prompt 2 of 3 ·' in prompt_text(small, 2), True)


def quote_of(text: str) -> str:
    return email1.quote(text)


def test_fill_split() -> None:
    """F13.11: prepare fills {{company}} (short) and {{listing_name}}, keeps
    every {{first_name}}."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        sheet = luka_sheet()
        set_cell(sheet, '_hooks', 'H91', 2, '{{company}} leasing')
        set_cell(sheet, '_hooks', 'H90', 2, '{{first_name}}, quick one')
        texts = {**LUKA_TEXTS, ('magnet', '92'): {'copy': '{{first_name}}, I can share a video of how it '
                                                          'works for {{company}}.\n\nIf we don\'t make you money, '
                                                          'we don\'t get paid.'}}
        res = prep(tmp, config_path=config(tmp, sheet, texts=texts))
        state = res['run'].load()['people']
        p = state['p-atrium-l4']
        check('F13.11 {{company}} leasing -> Atrium leasing', (p['hook_id'], p['subject_1']),
              ('H91', 'Atrium leasing'))
        h90 = [x for x in state.values() if x['hook_id'] == 'H90']
        check('F13.11 {{first_name}} kept in the subject', {x['subject_1'] for x in h90},
              {'{{first_name}}, quick one'})
        m92 = [x for x in state.values() if x['magnet_id'] == '92']
        check('F13.11 {{first_name}} kept, company filled in the Copy, paragraphs kept',
              bool(m92) and all(x['magnet_copy'] == f"{{{{first_name}}}}, I can share a video of how it works for "
                                f"{x['company_short']}.\n\nIf we don't make you money, we don't get paid."
                                for x in m92), True)
        check('F13.11 the prompt shows {{first_name}} kept',
              '{{first_name}}, I can share a video' in prompt_text(res), True)

        texts = {**LUKA_TEXTS, ('magnet', '91'): {
            'copy': "I can call the leasing line for {{listing_name}} at 8pm as a renter.\n\nI can send you "
                    'what I hear within 5 days if you are interested.',
            'email_2': '{{first_name}}, still happy to call the line for {{listing_name}} whenever you want it.'}}
        res = prep(tmp, config_path=config(tmp, texts=texts, name='ln.yaml'))
        people = res['run'].load()['people']
        m91 = [x for x in people.values() if x['magnet_id'] == '91']
        check('F13.11 a listing magnet: listing name filled, kept in values for emails 2-3',
              [(x['record_id'], '{{listing_name}}' in x['magnet_copy'], x['values']) for x in m91],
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
            plan['picks'] = [_canary('c1', 30, 'H90x92'), _canary('c2', 30, 'H90x91'),
                             _canary('c3', 30, 'H91x92'), _canary('c4', 30, 'H92x92'),
                             _canary('real', 30, 'H91x91', email='david@atriummgmt.com',
                                     account='acc-atrium')]
        path = plan_file(tmp, canaries, 'canary.json')
        res = prep(tmp, plan=path, batch='e2e-s2-canary')
        people = res['run'].load()['people']
        check('F22.12 3 pairs at one level across 2 hooks, one canary firm: all 3 produced',
              [(r, people[r]['hook_id'], people[r]['magnet_id'], people[r]['pinned']) for r in ('c1', 'c2', 'c3')],
              [('c1', 'H90', '92', True), ('c2', 'H90', '91', True), ('c3', 'H91', '92', True)])
        check('F22.12 a pin outside the fit stops no_pair_fits', stops(res['report']).get('c4'),
              'email1:no_pair_fits')
        check('F22.12 a pin on a real person is ignored', (people['real']['pinned'], 'real' in people),
              (False, True))
        res = prep(tmp, plan=path, batch='loop-oct26-b1')
        people = res['run'].load()['people']
        check('F22.12 a pin under a non-e2e batch is ignored',
              ({people[r]['pinned'] for r in people}, 'c4' in people), ({False}, True))


# ------------------------------------------------------------- near-verbatim

WRITER_FIX = os.path.join(FIX, 'responses', 'email1-01.json')
# Luka's good H91 x M92 email (2026-10-28), with the 'your leasing your'
# grammar fix his own draft still had.
LUKA_M92 = ("I help PM firms lower days on market. I would like to take responsibility for leasing your listings "
            "with my team of property managers and our proprietary AI. If we don't make you money, we don't get "
            "paid.\n\nI can share a video of how it works if you are interested.")
LOGIC = {'from': "That's why", 'to': 'I help PM firms lower days on market. I would like to', 'reason': 'logic',
         'why': 'the hook gives no reason'}
GRAMMAR = {'from': 'for your leasing your listings', 'to': 'for leasing your listings', 'reason': 'grammar',
           'why': 'typo: "your" twice'}


def write_resp(tmp: str, people: list, n: int = 1, name: str | None = None) -> str:
    path = os.path.join(tmp, name or f'email1-{n:02d}.json')
    with open(path, 'w') as f:
        json.dump({'prompt_n': n, 'people': people}, f)
    return path


def fixture_rows() -> list:
    with open(WRITER_FIX) as f:
        return json.load(f)['people']


def with_row(rid: str, **fields) -> list:
    """The fixture response with one person's row changed."""
    rows = fixture_rows()
    for r in rows:
        if r['record_id'] == rid:
            r.update(fields)
    return rows


def ingest_rows(tmp: str, rows: list, **kw) -> tuple[dict, dict]:
    res = prep(tmp, **kw)
    out = email1.ingest(res['run'], [write_resp(tmp, rows)], root=tmp)
    return out, res['run'].load()['people']


def maple_plan(tmp: str) -> str:
    """The fixture plan with Atrium's listing named 1420 Maple Ave (same
    dates), so the H91 Example's Willow Creek is a sample to replace."""
    with open(os.path.join(FIX, 'facts.json')) as f:
        facts = json.load(f)
    for row in facts['facts']:
        if row['account_id'] == 'acc-atrium' and row['name'] == 'listing_name':
            row['value'] = '1420 Maple Ave'
    path = os.path.join(tmp, 'facts-maple.json')
    with open(path, 'w') as f:
        json.dump(facts, f)
    return plan_file(tmp, lambda pl: pl.update(facts_paths=[path, pl['facts_paths'][1]]), 'maple.json')


def test_case_i_listing_filled() -> None:
    """(i) Example + Copy as typed with only the listing name filled passes."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        rows = with_row('p-atrium-l4', hook_text=H91_EXAMPLE.replace('Willow Creek', '1420 Maple Ave'),
                        magnet_text=M92_COPY, facts_used=['listing_name'],
                        changes=[{'from': 'Willow Creek', 'to': '1420 Maple Ave', 'reason': 'facts',
                                  'why': 'their listing, not the sample'}])
        out, people = ingest_rows(tmp, rows, plan=maple_plan(tmp))
        p = people['p-atrium-l4']
        check('(i) written, no stop', (p['status'], 'p-atrium-l4' in stops(out['report'])), ('written', False))
        check('(i) no required fixes', p['required_fixes'], [])
        check('(i) the texts kept', (p['hook_line'], p['magnet_line']),
              ('Your townhome at 1420 Maple Ave has been up since mid September.', M92_COPY))
        check('(i) balanced', out['report']['balanced'], True)
        rows = with_row('p-atrium-l4', hook_text=H91_EXAMPLE, magnet_text=M92_COPY, changes=[])
        out, people = ingest_rows(tmp, rows, plan=maple_plan(tmp))
        check('(i) the sample listing left in: written, missing_signal is a required fix',
              (people['p-atrium-l4']['status'],
               [f['code'] for f in people['p-atrium-l4']['required_fixes']]),
              ('written', ['email1:missing_signal']))


def test_case_ii_unlisted() -> None:
    """(ii) an unlisted word change stops email1:change_unlisted, with the words."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        rows = with_row('p-atrium-l4', magnet_text=LUKA_M92.replace('a video', 'a short video'))
        out, people = ingest_rows(tmp, rows)
        got = details(out['report']).get('p-atrium-l4')
        check('(ii) an added word stops change_unlisted', got and got[0], 'email1:change_unlisted')
        check('(ii) the detail names the words', got and 'magnet: "(nothing)" -> "short"' in got[1], True)
        check('(ii) stopped people never reach the verifier', people['p-atrium-l4']['writer_line'], '')
        rows = with_row('p-atrium-l4', magnet_text=LUKA_M92.replace('video', 'demo'))
        out, _people = ingest_rows(tmp, rows)
        check('(ii) a swapped word stops change_unlisted', stops(out['report']).get('p-atrium-l4'),
              'email1:change_unlisted')
        rows = with_row('p-atrium-l4', hook_text='Your home at Willow Creek has been up since mid September.')
        out, _people = ingest_rows(tmp, rows)
        check('(ii) a hook word too', stops(out['report']).get('p-atrium-l4'), 'email1:change_unlisted')
        rows = with_row('p-atrium-l4', changes=[LOGIC])
        out, _people = ingest_rows(tmp, rows)
        check('(ii) the grammar fix made but not listed', details(out['report']).get('p-atrium-l4'),
              ('email1:change_unlisted', 'magnet: "your" -> "(nothing)" is in no listed change'))
        check('(ii) balanced', out['report']['balanced'], True)
        check('(ii) the code is a registered stop', 'email1:change_unlisted' in REASONS['email1'], True)


def test_case_iii_luka_email() -> None:
    """(iii) Luka's own H91 x M92 email, the logic and grammar changes
    listed, passes with no required fix: his 'our proprietary AI' is his."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        out = email1.ingest(res['run'], [WRITER_FIX], root=tmp)
        p = res['run'].load()['people']['p-atrium-l4']
        check('(iii) the fixture row is Luka\'s email', (p['hook_line'], p['magnet_line']), (H91_EXAMPLE, LUKA_M92))
        check('(iii) the two listed changes', [(c['from'], c['to'], c['reason']) for c in p['changes']],
              [(LOGIC['from'], LOGIC['to'], 'logic'), (GRAMMAR['from'], GRAMMAR['to'], 'grammar')])
        check('(iii) written with no required fix', (p['status'], p['required_fixes']), ('written', []))
        check('(iii) no flag on him', [c for r, c in flag_pairs(out['report']) if r == 'p-atrium-l4'], [])
        check('(iii) the assembled email', p['email_1'],
              'Hi {{first_name}},\n\n' + H91_EXAMPLE + '\n\n' + LUKA_M92 + '\n\nBest,\nLuka')
        out, _people = ingest_rows(tmp, with_row('p-atrium-l4', changes=[dict(LOGIC, reason='style'), GRAMMAR]))
        check('(iii) the same email with a reason outside facts/grammar/logic: change_no_reason',
              stops(out['report']).get('p-atrium-l4'), 'email1:change_no_reason')
        out, _people = ingest_rows(tmp, with_row('p-atrium-l4', changes=[dict(LOGIC, why=''), GRAMMAR]))
        check('(iii) a change with no why: change_no_reason', stops(out['report']).get('p-atrium-l4'),
              'email1:change_no_reason')
        out, _people = ingest_rows(tmp, with_row('p-atrium-l4', changes=[{k: v for k, v in LOGIC.items()
                                                                           if k != 'reason'}, GRAMMAR]))
        check('(iii) a change with no reason key: change_no_reason', stops(out['report']).get('p-atrium-l4'),
              'email1:change_no_reason')
        extra = {'from': 'Willow Creek', 'to': 'Oak Court', 'reason': 'facts', 'why': 'their listing'}
        out, _people = ingest_rows(tmp, with_row('p-atrium-l4', changes=[LOGIC, GRAMMAR, extra]))
        check('(iii) a listed change that is not in the text: change_not_made',
              details(out['report']).get('p-atrium-l4'),
              ('email1:change_not_made', '"Willow Creek" -> "Oak Court": "to" is not in the final text'))


def test_case_iv_paragraphs() -> None:
    """(iv) paragraph breaks preserved in the assembled email_1; a moved or
    dropped break stops change_unlisted."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        email1.ingest(res['run'], [WRITER_FIX], root=tmp)
        people = res['run'].load()['people']
        for rid in WRITTEN:
            p = people[rid]
            want = 'Hi {{first_name}},\n\n' + p['hook_line'] + '\n\n' + p['magnet_line'] + '\n\nBest,\nLuka'
            check(f'(iv) {rid} email_1 = frame with both slots, every break kept', p['email_1'], want)
            check(f'(iv) {rid} the sheet Copy break is in email_1', p['email_1'].count('\n\n'),
                  3 + p['magnet_copy'].count('\n\n') + p['hook_example'].count('\n\n'))
        out, _people = ingest_rows(tmp, with_row('p-atrium-l4', magnet_text=LUKA_M92.replace('\n\n', ' ')))
        got = details(out['report']).get('p-atrium-l4')
        check('(iv) a dropped paragraph break stops change_unlisted', got and got[0], 'email1:change_unlisted')
        check('(iv) the detail says keep the breaks', got and 'keep the breaks as the sheet has them' in got[1], True)
        moved = LUKA_M92.replace(' If we', '\n\nIf we').replace(' paid.\n\nI can', ' paid. I can')
        out, _people = ingest_rows(tmp, with_row('p-atrium-l4', magnet_text=moved))
        check('(iv) a moved break stops too', stops(out['report']).get('p-atrium-l4'), 'email1:change_unlisted')
        out, _people = ingest_rows(tmp, with_row('p-atrium-l4', magnet_text=LUKA_M92.replace('\n\n', '\n\n\n\n')))
        check('(iv) extra blank lines are one break', stops(out['report']).get('p-atrium-l4'), None)
        res = prep(tmp, config_path=config(tmp, name='old.yaml', frame=OLD_FRAME))
        email1.ingest(res['run'], [WRITER_FIX], root=tmp)
        p = res['run'].load()['people']['p-atrium-l4']
        check('(iv) the frame comes from the config: the one-paragraph frame joins with a space',
              p['email_1'], 'Hi {{first_name}},\n\n' + H91_EXAMPLE + ' ' + LUKA_M92 + '\n\nBest,\nLuka')


def test_luka_hiring_email() -> None:
    """Luka's H92 x M92 email (stage 3): a facts change, three grammar fixes
    and two logic changes, listed, pass; his own 'I saw' and 'AI' are not
    flagged."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        sheet = flip(builder.swap_to_stage_3(luka_sheet()), 'H93', 'Idea')
        res = prep(tmp, config_path=config(tmp, sheet, 's3.yaml'))
        hook = H92_EXAMPLE.replace('Pure', 'Harbor').replace('tend come to use', 'tend to come to us')
        magnet = (M92_COPY.replace("That's why I take", "I'd take").replace('for your leasing your', 'for leasing your')
                  .replace('property managers', 'leasing agents'))
        changes = [{'from': 'Pure', 'to': 'Harbor', 'reason': 'facts', 'why': 'their firm, short name'},
                   {'from': 'tend come to use', 'to': 'tend to come to us', 'reason': 'grammar', 'why': 'two typos'},
                   {'from': "That's why I take", 'to': "I'd take", 'reason': 'logic', 'why': 'Luka\'s own fix'},
                   GRAMMAR,
                   {'from': 'property managers', 'to': 'leasing agents', 'reason': 'logic',
                    'why': 'they are hiring leasing agents'}]
        row = {'record_id': 'p-hire-l3', 'hook_text': hook, 'magnet_text': magnet, 'changes': changes,
               'facts_used': ['hiring_title'], 'hold': ''}
        out = email1.ingest(res['run'], [write_resp(tmp, [row])], root=tmp)
        p = res['run'].load()['people']['p-hire-l3']
        check('H92xM92 written with no stop and no required fix',
              (p['status'], p['required_fixes'], stops(out['report']).get('p-hire-l3')), ('written', [], None))
        check('H92xM92 three hook paragraphs then two magnet paragraphs', p['email_1'].split('\n\n')[1:6],
              ["I'll be honest, this is a cold email.", 'I saw Harbor is hiring a leasing agent.',
               'Most of our clients tend to come to us when looking to hire.',
               "I'd take responsibility for leasing your listings with my team of leasing agents and our "
               "proprietary AI. If we don't make you money, we don't get paid.",
               'I can share a video of how it works if you are interested.'])
        row = dict(row, hook_text=hook.replace('Harbor', 'Harbor Homes Realty'),
                   changes=[dict(changes[0], to='Harbor Homes Realty')] + changes[1:])
        out = email1.ingest(res['run'], [write_resp(tmp, [row])], root=tmp)
        p = res['run'].load()['people']['p-hire-l3']
        check('the full name in text and change: shortened in both, flagged, no stop',
              (p['status'], 'Harbor Homes Realty' in p['email_1'], p['changes'][0]['to'],
               ('p-hire-l3', 'email1:company_shortened') in flag_pairs(out['report'])),
              ('written', False, 'Harbor', True))


# ------------------------------------------------------------- check_text

def people_of(tmp: str) -> dict:
    return prep(tmp)['run'].load()['people']


def codes(person: dict, hook: str, magnet: str | None = None) -> list[str]:
    _h, _m, findings, _flags = email1.check_text(person, hook, magnet)
    return sorted(c for c, _ in findings)


def test_check_codes() -> None:
    """One case per check_text code, each alone (no false positives). Hard
    rules hold for every word; voice rules count only added words."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        people = people_of(tmp)
    p = people['p-atrium-l4']           # L4, H91 x M92, Willow Creek, 36 days
    h, m = H91_EXAMPLE, LUKA_M92
    check("CHK Luka's email: no findings, no flags", email1.check_text(p, h, m), (h, m, [], []))
    check("CHK Luka's own 'AI' (sheet text) is never says_ai", codes(p, h, M92_COPY), [])
    cases = [
        ('em_dash', h.replace('has been', '— has been'), m),
        ('em_dash', h, m.replace(', we', ' – we')),
        ('says_ai', h, m.replace('my team', 'my AI team')),
        ('says_ai', h.replace('townhome', 'A.I. townhome'), m),
        ('says_ai', h, m.replace('a video', 'an artificial intelligence video')),
        ('unfilled_variable', h, m.replace('your listings', 'your listings at {{company}}')),
        ('discovery_verb', 'I noticed your townhome at Willow Creek has been up since mid September.', m),
        ('discovery_verb', h, m.replace('I can share', 'I came across this, so I can share')),
        ('banned_tell', h, m.replace('take responsibility for', 'streamline')),
        ('invented_number', h.replace('mid September', '40 days'), m),
        ('missing_signal', h.replace('Willow Creek', 'your community'), m),
        ('bad_join', h, m.replace('if you are interested.', 'if you are interested?')),
        ('bad_join', h, m.replace('I can share', 'Would you like me to share').replace('if you are interested.', '')),
        ('bad_join', 'Hi David, ' + h, m),
        ('bad_join', h, m + '\n\nBest, Luka'),
    ]
    for code, hook, magnet in cases:
        check(f'CHK {code}: {(hook + " | " + magnet)[:60]!r}', codes(p, hook, magnet), [f'email1:{code}'])
    for word in ('said', 'aim', 'email', 'Thai'):
        check(f'CHK says_ai never matches {word!r}', codes(p, h, m.replace('a video', f'a {word} video')), [])
    check('CHK weeks from listing_days are allowed (36 // 7 = 5)',
          codes(p, h.replace('since mid September', 'for 5 weeks'), m), [])
    check('CHK a number in the sheet text is never invented (M91: 8pm, 5 days)',
          codes(people['p-blue-l2'], H90_EXAMPLE, people['p-blue-l2']['magnet_copy']), [])
    check('CHK {{first_name}} is not an unfilled variable', codes(p, '{{first_name}}, ' + h, m), [])
    hire = dict(p, hook=dict(p['hook'], signal='hiring'), hiring_title='Leasing Agent', listing_name='',
                hook_example=H92_EXAMPLE, allowed_numbers=[])
    hire_hook = H92_EXAMPLE.replace('Pure', 'Harbor').replace('tend come to use', 'tend to come to us')
    check("CHK Luka's own 'I saw' in H92 is never a discovery verb", codes(hire, hire_hook, m), [])
    check('CHK missing_signal hiring: the title named (a plural counts)',
          codes(hire, hire_hook.replace('a leasing agent', 'leasing agents'), m), [])
    check('CHK missing_signal hiring: title left out',
          codes(hire, hire_hook.replace('a leasing agent', 'staff'), m), ['email1:missing_signal'])

    check('CHK subject empty', codes(dict(p, subject_1=''), h, m), ['email1:subject'])
    check('CHK subject names the listing', codes(dict(p, subject_1='Willow Creek'), h, m), ['email1:subject'])
    check('CHK full_company_name in the subject', codes(dict(p, subject_1='Atrium Management Company leasing'), h, m),
          ['email1:full_company_name'])
    hook, magnet, findings, flags = email1.check_text(p, h, m.replace('your listings', 'Atrium Management '
                                                                       'Company listings'))
    check('CHK company_shortened: fixed and flagged, not a finding',
          ('Atrium listings' in magnet, findings, [c for c, _ in flags]), (True, [], ['email1:company_shortened']))
    light = dict(p, level='L2')
    check('CHK level_detail: L2 listing hook with added days',
          codes(light, h.replace('since mid September', 'for 36 days'), m), ['email1:level_detail'])
    check("CHK level_detail: L2 keeps the Example's own 'since mid September'", codes(light, h, m), [])
    check('CHK level_detail: L2 swaps the month for another month, fine',
          codes(light, h.replace('mid September', 'early October'), m), [])
    check('CHK caught my eye is a discovery verb and a banned tell',
          codes(p, h, m.replace('I can share', 'It caught my eye, so I can share')),
          ['email1:banned_tell', 'email1:discovery_verb'])
    check('CHK an empty magnet is a bad join', codes(p, h, ''), ['email1:bad_join'])
    check('CHK never short-circuits: several findings at once',
          codes(p, 'I noticed — an AI tool for 1420 Maple Ave at 99 days?', m),
          sorted(['email1:em_dash', 'email1:says_ai', 'email1:discovery_verb', 'email1:invented_number',
                  'email1:bad_join', 'email1:missing_signal']))
    check('CHK every code is a registered email1 flag',
          {f'email1:{c}' for c, _h, _m in cases} | {'email1:subject', 'email1:full_company_name',
                                                     'email1:level_detail', 'email1:company_shortened'}
          <= FLAGS['email1'], True)
    check('CHK check_email1 (the report tables\' shape) = check_text with the current magnet',
          email1.check_email1(h, dict(p, magnet_line=m)), (h, [], []))


def test_verbatim_unit() -> None:
    """verbatim_problems on its own: punctuation, curly quotes, a pure
    insertion and deletion, one change covering a phrase used twice."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        p = people_of(tmp)['p-atrium-l4']
    vp = email1.verbatim_problems
    check('VB nothing changed, nothing listed', vp(p, H91_EXAMPLE, M92_COPY, []), [])
    check('VB a full stop next to a listed phrase still matches',
          vp(p, H91_EXAMPLE.replace('mid September.', 'early October.'), M92_COPY,
             [{'from': 'mid September', 'to': 'early October', 'reason': 'facts', 'why': 'listed date'}]), [])
    check('VB curly apostrophes are the same word', vp(p, H91_EXAMPLE, M92_COPY.replace("'", '’'), []), [])
    check('VB a pure deletion with from only',
          vp(p, H91_EXAMPLE, M92_COPY.replace(' of how it works', ''),
             [{'from': ' of how it works', 'to': '', 'reason': 'logic', 'why': 'x'}]), [])
    check('VB a pure insertion with to only',
          vp(p, H91_EXAMPLE, M92_COPY.replace('a video', 'a short video'),
             [{'from': '', 'to': 'short', 'reason': 'grammar', 'why': 'x'}]), [])
    check('VB a change that changes nothing', vp(p, H91_EXAMPLE, M92_COPY,
                                                 [{'from': 'video', 'to': 'video', 'reason': 'grammar', 'why': 'x'}]),
          [('email1:change_not_made', '"video" -> "video": changes nothing')])
    check('VB "from" not in the sheet text',
          [c for c, _ in vp(p, H91_EXAMPLE, M92_COPY, [{'from': 'Oak Court', 'to': 'Willow Creek',
                                                        'reason': 'facts', 'why': 'x'}])],
          ['email1:change_not_made'])
    check('VB a change mark only covers its own words',
          [c for c, _ in vp(p, H91_EXAMPLE.replace('townhome', 'home'), M92_COPY.replace('video', 'demo'),
                            [{'from': 'video', 'to': 'demo', 'reason': 'logic', 'why': 'x'}])],
          ['email1:change_unlisted'])


# ----------------------------------------------------------------- ingest

def test_ingest_fixture() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        out = email1.ingest(res['run'], [WRITER_FIX], root=tmp)
        check('ING no error', out['error'], None)
        check('ING written', out['written'], WRITTEN)
        check('ING balanced', out['report']['balanced'], True)
        check('ING prepare stops carried', len(stage_of(out['report'])['stopped']), 7)
        state = res['run'].load()
        check('ING status written', {state['people'][r]['status'] for r in WRITTEN}, {'written'})
        check('ING the fixture texts are clean', {r: state['people'][r]['required_fixes'] for r in WRITTEN},
              {r: [] for r in WRITTEN})
        p = state['people']['p-oak-l1']
        check("ING a grammar fix in the Copy (Oak Rentals's -> Oak Rentals')",
              (p['magnet_line'].startswith("I can call Oak Rentals' leasing line"), p['changes'][0]['reason']),
              (True, 'grammar'))
        check('ING the written answer is kept for the verifier', sorted(p['written']),
              ['changes', 'hook_text', 'magnet_text'])
        check('ING frame follows the current magnet', p['frame'],
              'Hi {{first_name}},\n\n{{hook}}\n\n' + p['magnet_line'] + '\n\nBest,\nLuka')
        check('ING the sheet texts never change', (p['hook_example'], p['magnet_copy']),
              (H90_EXAMPLE, M91_COPY.replace('{{company}}', 'Oak Rentals')))
        text, code = email1.render(out, 'ingest')
        check('ING render exit 0', code, 0)


def test_ingest_stops() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        rows = fixture_rows()

        res = prep(tmp)
        out = email1.ingest(res['run'], [write_resp(tmp, rows[:4])], root=tmp)
        check('ING a response one person short: the chunk stops not_in_response',
              {r: stops(out['report'])[r] for r in WRITTEN}, {r: 'email1:not_in_response' for r in WRITTEN})
        check('ING not_in_response balanced', out['report']['balanced'], True)

        res = prep(tmp)
        extra = dict(copy.deepcopy(rows[0]), record_id='p-extra')
        out = email1.ingest(res['run'], [write_resp(tmp, rows + [extra])], root=tmp)
        check('ING a response one person long: the chunk stops not_in_response too',
              {r: stops(out['report'])[r] for r in WRITTEN}, {r: 'email1:not_in_response' for r in WRITTEN})
        check('ING one person long: nobody written', out['written'], [])

        bad = copy.deepcopy(rows)
        bad[0]['magnet_text'] = LUKA_M92.replace('I can share', 'I noticed you, and I can share')
        bad[0]['changes'] = [LOGIC, GRAMMAR, {'from': '', 'to': 'noticed you, and I', 'reason': 'logic',
                                              'why': 'a bridge'}]
        bad[1] = {'record_id': 'p-atrium-l3', 'hook_text': '', 'magnet_text': '', 'changes': [],
                  'facts_used': [], 'hold': 'left the firm'}
        bad[2] = {'record_id': 'p-blue-l2', 'hook_text': '', 'magnet_text': '', 'changes': [], 'hold': ''}
        bad[3]['record_id'] = 'p-nobody'
        bad[4]['changes'] = 'none'
        out, people = ingest_rows(tmp, bad)
        got = stops(out['report'])
        check('ING held_by_writer', got.get('p-atrium-l3'), 'email1:held_by_writer')
        check('ING empty texts with no hold is bad_shape', got.get('p-blue-l2'), 'email1:bad_shape')
        check('ING a person missing from a full-length response: no_response', got.get('p-oak-l1'),
              'email1:no_response')
        check('ING changes not a list: bad_shape', got.get('p-hire-l3'), 'email1:bad_shape')
        check('ING a listed change with a rule finding passes as a required fix',
              ('p-atrium-l4' in out['written'], [f['code'] for f in people['p-atrium-l4']['required_fixes']]),
              (True, ['email1:discovery_verb']))
        check('ING findings are flags in the report',
              ('p-atrium-l4', 'email1:discovery_verb') in flag_pairs(out['report']), True)
        check('ING stopped people carry the stop', people['p-atrium-l3']['stop']['reason'], 'email1:held_by_writer')
        check('ING mixed: balanced', out['report']['balanced'], True)
        check('ING every stop is registered', set(got.values()) <= REASONS['email1'], True)

        res = prep(tmp)
        broken = os.path.join(tmp, 'email1-01.json')
        with open(broken, 'w') as f:
            f.write('{not json')
        out = email1.ingest(res['run'], [broken], root=tmp)
        check('ING unreadable response: the chunk is bad_shape', set(stops(out['report'])[r] for r in WRITTEN),
              {'email1:bad_shape'})
        res = prep(tmp)
        out = email1.ingest(res['run'], [], root=tmp)
        check('ING no response file: no_response', set(stops(out['report'])[r] for r in WRITTEN),
              {'email1:no_response'})
        res = prep(tmp)
        other = copy.deepcopy(rows)
        other[0]['hook_text'] = H91_EXAMPLE.replace('mid', 'early')
        out = email1.ingest(res['run'], [write_resp(tmp, rows), write_resp(tmp, other, name='x-01.json')], root=tmp)
        check('ING conflicting answers: bad_shape', stops(out['report']).get('p-atrium-l4'), 'email1:bad_shape')


def test_vocabulary_and_no_api() -> None:
    for code in ('bad_input', 'duplicate', 'not_email', 'no_email', 'no_pair_fits', 'config_copy',
                 'not_in_response', 'no_response', 'bad_shape', 'held_by_writer', 'change_no_reason',
                 'change_not_made', 'change_unlisted'):
        check(f'VOC stop email1:{code}', f'email1:{code}' in REASONS['email1'], True)
    for code in ('says_ai', 'em_dash', 'full_company_name', 'company_shortened', 'unfilled_variable', 'subject',
                 'discovery_verb', 'banned_tell', 'invented_number', 'missing_signal', 'bad_join',
                 'level_detail', 'pair_partial'):
        check(f'VOC flag email1:{code}', f'email1:{code}' in FLAGS['email1'], True)
        check(f'VOC email1:{code} is not a stop', f'email1:{code}' in REASONS['email1'], False)
    for code in ('too_long', 'same_shape', 'long_email'):
        check(f'VOC the one-fresh-line check email1:{code} is gone',
              f'email1:{code}' in FLAGS['email1'] | FLAGS['verify1'] | REASONS['email1'], False)
    for code in ('not_in_response', 'no_response', 'bad_shape', 'hold', 'fix_failed', 'fix_not_allowed'):
        check(f'VOC stop verify1:{code}', f'verify1:{code}' in REASONS['verify1'], True)
    check('VOC verify1 flags', FLAGS['verify1'], frozenset({'verify1:fixed', 'email1:company_shortened'}))
    for code in ('bad_input', 'duplicate', 'signal_off', 'no_identity', 'cap_reached', 'treg_refused'):
        check(f'VOC stop hiring:{code}', f'hiring:{code}' in REASONS['hiring'], True)
    for code in ('linkedin_differs', 'no_linkedin', 'indeed_unknown', 'name_dropped', 'stale_only',
                 'title_rejected', 'canary_failed'):
        check(f'VOC flag hiring:{code}', f'hiring:{code}' in FLAGS['hiring'], True)
    for name in ('email1.py', 'email1_verify.py'):
        path = os.path.join(HERE, name)
        if os.path.exists(path):
            with open(path) as f:
                src = f.read()
            for word in ('anthropic', 'openrouter', 'api.openai', 'complete_json', 'messages.create'):
                check(f'F11.1 {name} never names {word}', word in src.lower(), False)
            check(f'{name} never hard-codes the frame', ('Hi {{first_name}}' in src, 'Best,\\nLuka' in src),
                  (False, False))


def test_cli_round_trip() -> None:
    from . import state as state_mod
    from .__main__ import main as cli

    saved = (state_mod._default_root, email1._default_attio)
    with tempfile.TemporaryDirectory() as tmp, no_network():
        state_mod._default_root = lambda: tmp
        email1._default_attio = FakeAttio
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli(['email1', 'prepare', '--plan', PLAN, '--batch', BATCH, '--config', config(tmp),
                          '--today', TODAY, '--facts', 'tools/research/fixtures/email1/hiring.json'])
            out = buf.getvalue().splitlines()
            check('CLI prepare exit 0', rc, 0)
            check('CLI prepare prints run, then the prompt', (out[0].startswith('run '),
                  out[1].endswith('/prompts/email1-01.md')), (True, True))
            run_id = out[0].split()[1]
            check('CLI run label from the batch', run_id.endswith(f'{BATCH}-email1'), True)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli(['email1', 'ingest', WRITER_FIX, '--run', run_id])
            check('CLI ingest exit 0', rc, 0)
            check('CLI ingest balanced', 'email1  arrived 12  passed 5  stopped 7  BALANCED' in buf.getvalue(), True)
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli(['email1', 'prepare', '--plan', PLAN, '--config', config(tmp), '--today', TODAY])
            check('CLI no --batch: exit 1 with 0 prompts', (rc, '0 prompts written' in buf.getvalue()), (1, True))
        finally:
            state_mod._default_root, email1._default_attio = saved


# ------------------------------------------- pair emails (Luka 2026-10-30)

# Luka's email 1 for a pair, written once, slots only. H91 x M92 uses every
# listing slot; H90 x M91 only the firm; H90 x M92 the hiring role.
PAIR_LISTING = {'subject': 'leasing at {{company}}',
                'body': ('Hi {{first_name}},\n\nYour {{listing_name}} has been up {{listing_age}} now.\n\n'
                         "That's why I'd take leasing off {{company}}'s hands. If we don't make you money, "
                         "we don't get paid.\n\nBest,\nLuka")}
PAIR_FIRM = {'subject': 'a question for {{company}}',
             'body': "Hi {{first_name}},\n\nI'll be honest, this is a cold email to {{company}}.\n\nBest,\nLuka"}
PAIR_HIRING = {'subject': 'your {{hiring_role}} hire',
               'body': 'Hi {{first_name}},\n\nSaw {{company}} is hiring a {{hiring_role}}.\n\nBest,\nLuka'}
# What code fills for p-atrium-l4 (Atrium, Willow Creek, listing_days 36).
ATRIUM_BODY = ("Hi {{first_name}},\n\nYour Willow Creek has been up 5 weeks now.\n\n"
               "That's why I'd take leasing off Atrium's hands. If we don't make you money, we don't get paid."
               "\n\nBest,\nLuka")


def pair_config(tmp: str, pairs: dict, sheet=None, name: str = 'pairs.yaml') -> str:
    """config() plus pair emails, version recomputed the way loads does."""
    cfg = oc.load(config(tmp, sheet, name='base-' + name))
    canon = oc._version_canon(cfg.hooks, cfg.magnets, cfg.assets, cfg.ticks, cfg.email_1_frame, pair_emails=pairs)
    cfg = replace(cfg, pair_emails=dict(pairs), version='oc-' + hashlib.sha256(canon.encode()).hexdigest()[:10])
    path = os.path.join(tmp, name)
    with open(path, 'w') as f:
        f.write(oc.dumps(cfg))
    check(f'{name}: pair config loads with its pair emails', oc.load(path).pair_emails, dict(pairs))
    return path


def test_pair_email_code_fill() -> None:
    """A pair email is Luka's text with the slots filled by code: subject
    and body exact, the writer prompt says FINAL (ok or hold only), and an
    ok answer writes exactly that text; the verifier's pass keeps it."""
    from . import email1_verify
    with tempfile.TemporaryDirectory() as tmp, no_network():
        cfg_path = pair_config(tmp, {('H91', '92'): PAIR_LISTING, ('H90', '91'): PAIR_FIRM})
        res = prep(tmp, config_path=cfg_path)
        people = res['run'].load()['people']
        p = people['p-atrium-l4']
        check('pair: subject filled by code', p['subject_1'], 'leasing at Atrium')
        check('pair: body filled by code, exactly', p['pair_body'], ATRIUM_BODY)
        check('pair: slots used', p['slots'], {'first_name': '{{first_name}}', 'listing_name': 'Willow Creek',
                                               'listing_age': '5 weeks', 'company': 'Atrium'})
        check('pair: arrives as Luka wrote it', email1.arriving(p), 'Subject: leasing at Atrium\n\n' + ATRIUM_BODY)
        check('pair: every H90xM91 person gets the firm email',
              sorted(r for r, x in people.items() if x.get('pair_email') and x['magnet_id'] == '91'),
              ['p-atrium-l3', 'p-blue-l2', 'p-oak-l1'])
        check('pair: Blue Hill short name in its body', people['p-blue-l2']['pair_body'],
              "Hi {{first_name}},\n\nI'll be honest, this is a cold email to Blue Hill.\n\nBest,\nLuka")
        text = prompt_text(res)
        check('pair: prompt carries the FINAL task once', text.count(email1.PAIR_TASK), 1)
        blk = block(text, 'p-atrium-l4')
        check('pair: block says FINAL, shows the template and the filled email',
              ('FINAL' in blk, '{{listing_age}}' in blk, quote_of('Your Willow Creek has been up 5 weeks now.') in blk,
               'listing_age}} = "5 weeks"' in blk), (True, True, True, True))
        check('pair: the H90xM92 frame person keeps the frame block', '- FINAL:' in block(text, 'p-hire-l3'), False)

        ok = [{'record_id': r, 'verdict': 'ok', 'hold': ''} for r in people if people[r].get('pair_email')]
        frame_row = [r for r in fixture_rows() if r['record_id'] == 'p-hire-l3']
        out = email1.ingest(res['run'], [write_resp(tmp, ok + frame_row)], root=tmp)
        people = res['run'].load()['people']
        check('pair: ok -> written, email_1 is the code-filled body exactly',
              (people['p-atrium-l4']['status'], people['p-atrium-l4']['email_1']), ('written', ATRIUM_BODY))
        check('pair: no stops', stops(out['report']).get('p-atrium-l4'), None)

        verify = email1_verify.verify_prepare(res['run'], root=tmp)
        check('pair: verify-prepare wrote a prompt', len(verify['prompts']), 1)
        vrows = [{'record_id': r, 'verdict': 'pass', 'reasons': []} for r in people
                 if people[r]['status'] == 'written']
        vpath = os.path.join(tmp, 'verify1-01.json')
        with open(vpath, 'w') as f:
            json.dump({'stage': 'verify1', 'prompt_n': 1, 'people': vrows}, f)
        vout = email1_verify.verify_ingest(res['run'], [vpath], root=tmp)
        with open(vout['verified_path']) as f:
            verified = json.load(f)['people']
        check('pair: verifier pass keeps the email exactly', (verified.get('p-atrium-l4') or {}).get('email_1'),
              ATRIUM_BODY)
        check('pair: verifier pass keeps the subject', (verified.get('p-atrium-l4') or {}).get('subject_1'),
              'leasing at Atrium')
        fixed = dict(vrows[0], verdict='fix', hook_text=people[vrows[0]['record_id']]['pair_body'] + '!',
                     magnet_text='x', changes=[])
        with open(vpath, 'w') as f:
            json.dump({'stage': 'verify1', 'prompt_n': 1, 'people': [fixed] + vrows[1:]}, f)
        vout = email1_verify.verify_ingest(res['run'], [vpath], root=tmp)
        check('pair: a verifier fix that changes the email stops it',
              stops(vout['report'], 'verify1').get(fixed['record_id']), 'verify1:fix_failed')


def test_pair_email_slot_missing_holds() -> None:
    """A slot with no value for this person holds them (never a blank)."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp, config_path=pair_config(tmp, {('H90', '91'): PAIR_LISTING}))
        got = details(res['report'])
        check('slot_missing: no listing -> held with slot_missing:listing_name',
              (got['p-oak-l1'][0], got['p-oak-l1'][1].split(':')[:2], 'also listing_age' in got['p-oak-l1'][1]),
              ('email1:config_copy', ['slot_missing', 'listing_name'], True))
        check('slot_missing: a listing with no day count -> slot_missing:listing_age',
              got['p-blue-l2'][1].split(':')[:2], ['slot_missing', 'listing_age'])
        people = res['run'].load()['people']
        check('slot_missing: held people get no prompt, Atrium (listing + days) does',
              sorted(people), ['p-atrium-l3', 'p-atrium-l4', 'p-hire-l3'])
        check('slot_missing: Atrium L3 filled', people['p-atrium-l3']['pair_body'], ATRIUM_BODY)
    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp, config_path=pair_config(tmp, {('H90', '91'): PAIR_HIRING}))
        got = details(res['report'])
        check('slot_missing: no hiring fact -> held with slot_missing:hiring_role',
              sorted(r for r, (c, d) in got.items() if d.startswith('slot_missing:hiring_role')),
              ['p-atrium-l3', 'p-blank-co', 'p-blue-l2', 'p-oak-l1'])
        check('slot_missing: every missing slot named', 'also company' in got['p-blank-co'][1], True)
    with tempfile.TemporaryDirectory() as tmp, no_network():
        sheet = flip(builder.swap_to_stage_3(luka_sheet()), 'H93', 'Idea')
        res = prep(tmp, config_path=pair_config(tmp, {('H92', '92'): PAIR_HIRING}, sheet, 's3p.yaml'))
        p = res['run'].load()['people']['p-hire-l3']
        check('hiring_role: filled from the hiring_title fact', (p['subject_1'], p['pair_body']),
              ('your Leasing Agent hire', 'Hi {{first_name}},\n\nSaw Harbor is hiring a Leasing Agent.\n\nBest,\nLuka'))
    check('listing_age renderings', [email1.listing_age(x) for x in (35, '41', 69, 13, 1, 0, '', None, 'x')],
          ['5 weeks', '5 weeks', '9 weeks', '13 days', '1 day', '', '', '', ''])


def test_pair_email_change_refused() -> None:
    """Any returned text that differs from the code-filled email by one
    character stops the person; the exact text, ok, and hold behave."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        cfg_path = pair_config(tmp, {('H91', '92'): PAIR_LISTING, ('H90', '91'): PAIR_FIRM})
        rid = 'p-atrium-l4'
        cases = [
            ('one char in email_1', {'verdict': 'ok', 'email_1': ATRIUM_BODY.replace('5 weeks', '5 weeks.')},
             'email1:change_unlisted'),
            ('one word in hook_text', {'verdict': 'ok', 'hook_text': ATRIUM_BODY.replace('leasing off', 'leasing of')},
             'email1:change_unlisted'),
            ('a subject edit', {'verdict': 'ok', 'subject': 'Leasing at Atrium'}, 'email1:change_unlisted'),
            ('a listed change', {'verdict': 'ok', 'changes': [GRAMMAR]}, 'email1:change_unlisted'),
            ('hold with a reason', {'verdict': 'hold', 'hold': 'the listing is commercial'}, 'email1:held_by_writer'),
            ('hold text alone', {'hold': 'slot reads badly'}, 'email1:held_by_writer'),
            ('no verdict', {}, 'email1:bad_shape'),
            ('the exact text back', {'verdict': 'ok', 'email_1': ATRIUM_BODY, 'subject': 'leasing at Atrium'}, None),
        ]
        others = [{'record_id': r, 'verdict': 'ok'} for r in ('p-atrium-l3', 'p-blue-l2', 'p-oak-l1')]
        others += [r for r in fixture_rows() if r['record_id'] == 'p-hire-l3']
        for label, answer, want in cases:
            res = prep(tmp, config_path=cfg_path)
            out = email1.ingest(res['run'], [write_resp(tmp, [dict({'record_id': rid}, **answer)] + others)],
                                root=tmp)
            p = res['run'].load()['people'][rid]
            check(f'pair answer, {label}: stop', stops(out['report']).get(rid), want)
            check(f'pair answer, {label}: email_1', p['email_1'], ATRIUM_BODY if want is None else '')
        check('pair_problems: one char differs', [c for c, _ in email1.verbatim_problems(
            {'pair_email': True, 'pair_body': 'abc'}, 'abd', '', [])], ['email1:change_unlisted'])
        check('pair_problems: exact passes', email1.verbatim_problems(
            {'pair_email': True, 'pair_body': 'abc'}, 'abc', '', []), [])


def test_frame_path_unchanged_without_pair_email() -> None:
    """A pair with no pair email keeps today's frame path: same state, same
    prompt (only the config version line differs)."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        base = prep(tmp, config_path=config(tmp, name='plain.yaml'))
        other = prep(tmp, config_path=pair_config(tmp, {('H93', '91'): PAIR_FIRM}))
        b_people, o_people = base['run'].load()['people'], other['run'].load()['people']
        strip = lambda d: {k: v for k, v in d.items() if k != 'config_version'}  # noqa: E731
        check('frame path: same people', sorted(o_people), sorted(b_people))
        for rid in b_people:
            check(f'frame path: {rid} state unchanged', strip(o_people[rid]), strip(b_people[rid]))
        bt = prompt_text(base).replace(base['run'].run_id, 'RUN').replace(b_people['p-oak-l1']['config_version'], 'V')
        ot = prompt_text(other).replace(other['run'].run_id, 'RUN').replace(o_people['p-oak-l1']['config_version'], 'V')
        check('frame path: prompt byte-identical', ot, bt)
        mixed = prep(tmp, config_path=pair_config(tmp, {('H91', '92'): PAIR_LISTING}, name='mixed.yaml'))
        m_people = mixed['run'].load()['people']
        for rid in ('p-atrium-l3', 'p-blue-l2', 'p-oak-l1', 'p-hire-l3'):
            check(f'frame path next to a pair person: {rid} state unchanged',
                  strip(m_people[rid]), strip(b_people[rid]))
            check(f'frame path next to a pair person: {rid} block unchanged',
                  block(prompt_text(mixed), rid).split('\nThis prompt has')[0],
                  block(prompt_text(base), rid).split('\nThis prompt has')[0])


TESTS = [test_prepare_stops, test_prepare_texts, test_prepare_inputs, test_prompt, test_fill_split,
         test_pin_pair, test_case_i_listing_filled, test_case_ii_unlisted, test_case_iii_luka_email,
         test_case_iv_paragraphs, test_luka_hiring_email, test_check_codes, test_verbatim_unit,
         test_ingest_fixture, test_ingest_stops, test_vocabulary_and_no_api, test_cli_round_trip,
         test_pair_email_code_fill, test_pair_email_slot_missing_holds, test_pair_email_change_refused,
         test_frame_path_unchanged_without_pair_email]


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - a crash is a failure, not an abort
            FAILURES.append(f'{fn.__name__} raised {type(e).__name__}: {e}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print(f'  - {f}')
        return 1
    print(f'all email1 tests passed ({len(TESTS)} test functions)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
