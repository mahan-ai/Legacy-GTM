"""
Tests for the sales email 1 verifier stage (email1_verify.py, WV-2; PRD
F11.5 to F11.8, F11.10), near-verbatim since Luka's 2026-10-28 ruling: the
verifier sees each person's Example, Copy, final texts and changes, rejects
any change whose reason is not true, and may itself only fix grammar or
logic. Builds on test_email1's fixtures and harness: the final plan, the
facts, the writer response (Luka's H91 x M92 email among them), a
builder-made config, a fake Attio. Plus fixtures/email1/responses/verify1-01.json.

    python3 -m tools.research.test_email1_verify

No network. No writes outside tempfile.TemporaryDirectory().
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
from contextlib import redirect_stdout

from . import email1, email1_verify
from .reasons import FLAGS, REASONS
from .test_email1 import (BATCH, FIX, GRAMMAR, H90_EXAMPLE, H91_EXAMPLE, LOGIC, LUKA_M92, M91_COPY, PLAN, TODAY,
                          WRITTEN, FakeAttio, config, fixture_rows, no_network, prep, stage_of, stops,
                          write_resp)

FAILURES: list[str] = []
VERIFY_FIX = os.path.join(FIX, 'responses', 'verify1-01.json')
WRITER_FIX = os.path.join(FIX, 'responses', 'email1-01.json')
ATRIUM_M91 = M91_COPY.replace('{{company}}', 'Atrium')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


def written_run(tmp: str, rows: list | None = None, **kw):
    """prepare + the writer response (the fixture by default) + verify-prepare."""
    res = prep(tmp, **kw)
    path = WRITER_FIX if rows is None else write_resp(tmp, rows)
    email1.ingest(res['run'], [path], root=tmp)
    vp = email1_verify.verify_prepare(res['run'], root=tmp)
    return res['run'], vp


def verify_rows() -> list:
    with open(VERIFY_FIX) as f:
        return json.load(f)['people']


def row_of(rows: list, rid: str) -> dict:
    return next(r for r in rows if r['record_id'] == rid)


def write_verify(tmp: str, people: list, n: int = 1, name: str | None = None) -> str:
    path = os.path.join(tmp, name or f'verify1-{n:02d}.json')
    with open(path, 'w') as f:
        json.dump({'stage': 'verify1', 'prompt_n': n, 'people': people}, f)
    return path


def flags_of(report: dict) -> list[tuple[str, str]]:
    return [(f['id'], f['reason']) for f in stage_of(report, 'verify1')['flags']]


def details(report: dict) -> dict:
    return {s['id']: (s['reason'], s['detail']) for s in stage_of(report, 'verify1')['stopped']}


def test_verify_prompt() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        run, vp = written_run(tmp)
        check('VP one prompt', [os.path.basename(p) for p in vp['prompts']], ['verify1-01.md'])
        check('VP balanced', vp['report']['balanced'], True)
        with open(vp['prompts'][0]) as f:
            text = f.read()
        first = text.splitlines()[0]
        check('VP skills line', ('.claude/skills/human-copy/SKILL.md' in first, '~/.claude' in text), (True, False))
        check('VP header', f'# Sales email 1 · verifier · prompt 1 of 1 · run {run.run_id}' in text, True)
        for needle in ('You are the last reader before Luka', 'did not write these',
                       "I don't want it to change much about the example unless there is a grammatical or "
                       'logical reason to change it.', 'Reject every change whose reason is not true',
                       '6 of 19 past sales repliers took us for a renter', 'applying for the job',
                       'no sample fact from the Example left in',
                       'Never pass while a required fix is still open', 'add your own changes ONLY for grammar or '
                       'logic (never a facts change of your own)', 'Always give your reasons, also on a pass'):
            check(f'VP task says {needle[:40]!r}', needle in text, True)
        check('VP schema has stage, prompt_n, the texts and changes, no batch',
              ('"stage": "verify1", "prompt_n": 1' in text, '"hook_text": ""' in text, '"magnet_text": ""' in text,
               '"changes": [{' in text, '"batch"' in text), (True, True, True, True, False))
        state = run.load()['people']
        p = state['p-atrium-l4']
        b = text[text.index('### p-atrium-l4'):text.index('### p-atrium-l3')]
        check('VP the Example and the Copy as typed', (email1.quote(H91_EXAMPLE) in b,
                                                       email1.quote(p['magnet_copy']) in b), (True, True))
        check("VP the writer's changes, one per line",
              ('  - "That\'s why" -> "I help PM firms lower days on market. I would like to" · logic · '
               'the hook gives no reason' in b, '"for your leasing your listings" -> "for leasing your listings" · '
               'grammar' in b), (True, True))
        check('VP the whole email as it will arrive, paragraphs kept',
              email1.quote('Subject: leasing calls\n\nHi {{first_name}},\n\n' + H91_EXAMPLE + '\n\n' + LUKA_M92 +
                           '\n\nBest,\nLuka') in b, True)
        check('VP required fixes: none on a clean email', '- required fixes: none' in b, True)
        check('VP no changes shown as none', "- the writer's changes: none (the sheet text as typed)" in text, True)
        check('VP count assertion', 'exactly 5 entries' in text, True)
        check('VP response path', f"Write the JSON to: {run.response_path('verify1', 1)}" in text, True)

    with tempfile.TemporaryDirectory() as tmp, no_network():
        rows = fixture_rows()
        row_of(rows, 'p-atrium-l3')['magnet_text'] = ATRIUM_M91.replace('I can call', 'I noticed you, so I can call')
        row_of(rows, 'p-atrium-l3')['changes'] = [{'from': 'I can call', 'to': 'I noticed you, so I can call',
                                                   'reason': 'logic', 'why': 'a bridge'}]
        run, vp = written_run(tmp, rows)
        with open(vp['prompts'][0]) as f:
            text = f.read()
        check('VP a writer finding is listed as a required fix', '  - email1:discovery_verb:' in text, True)


def test_verdicts() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        run, _vp = written_run(tmp)
        out = email1_verify.verify_ingest(run, [VERIFY_FIX], root=tmp)
        check('VI no error', out['error'], None)
        check('VI pass and fix verified', sorted(out['verified']),
              sorted(['p-atrium-l4', 'p-atrium-l3', 'p-blue-l2', 'p-hire-l3']))
        check('VI hold stops verify1:hold', stops(out['report'], 'verify1'), {'p-oak-l1': 'verify1:hold'})
        check('VI the rejected change is flagged verify1:fixed',
              [r for r, c in flags_of(out['report']) if c == 'verify1:fixed'], ['p-atrium-l3'])
        state = run.load()['people']
        check("VI the reject put Luka's words back, changes now empty",
              (state['p-atrium-l3']['magnet_line'], state['p-atrium-l3']['changes']), (ATRIUM_M91, []))
        check('VI the fixed email_1', out['verified']['p-atrium-l3']['email_1'],
              'Hi {{first_name}},\n\n' + H90_EXAMPLE + '\n\n' + ATRIUM_M91 + '\n\nBest,\nLuka')
        check("VI a pass keeps the writer's texts (Luka's H91 x M92 email)", out['verified']['p-atrium-l4']['email_1'],
              'Hi {{first_name}},\n\n' + H91_EXAMPLE + '\n\n' + LUKA_M92 + '\n\nBest,\nLuka')
        check('VI balanced', out['report']['balanced'], True)
        check('VI statuses', {r: state[r]['status'] for r in WRITTEN},
              {'p-atrium-l4': 'verified', 'p-atrium-l3': 'verified', 'p-blue-l2': 'verified',
               'p-oak-l1': 'stopped', 'p-hire-l3': 'verified'})

        # the verifier's own grammar fix (a dash) is allowed; its own facts change is not
        run, _vp = written_run(tmp)
        rows = verify_rows()
        blue = row_of(rows, 'p-blue-l2')
        blue.update(verdict='fix', reasons=['"Blue Hill\'s" reads fine; "a renter and" kept'],
                    hook_text=H90_EXAMPLE.replace("I'll be honest, this", "I'll be honest: this"),
                    magnet_text=M91_COPY.replace('{{company}}', 'Blue Hill'),
                    changes=[{'from': "honest, this", 'to': 'honest: this', 'reason': 'grammar', 'why': 'a colon'}])
        atrium = row_of(rows, 'p-atrium-l4')
        atrium.update(verdict='fix', reasons=['the month is wrong'],
                      hook_text=H91_EXAMPLE.replace('mid September', 'late September'), magnet_text=LUKA_M92,
                      changes=[LOGIC, GRAMMAR, {'from': 'mid September', 'to': 'late September', 'reason': 'facts',
                                                'why': 'listed 2026-09-20'}])
        out = email1_verify.verify_ingest(run, [write_verify(tmp, rows)], root=tmp)
        got = details(out['report'])
        check('VI a verifier grammar fix of its own passes', 'p-blue-l2' in out['verified'], True)
        check('VI a verifier facts change of its own: fix_not_allowed', got.get('p-atrium-l4', ('',))[0],
              'verify1:fix_not_allowed')
        check('VI fix_not_allowed names the change', 'the verifier may only fix grammar or logic' in
              got.get('p-atrium-l4', ('', ''))[1], True)

        # a fix that changes a word it never lists, or adds "ai": fix_failed with the codes
        run, _vp = written_run(tmp)
        rows = verify_rows()
        row_of(rows, 'p-atrium-l3').update(magnet_text=ATRIUM_M91.replace('renter', 'tenant'))
        row_of(rows, 'p-blue-l2').update(verdict='fix', reasons=['x'], hook_text=H90_EXAMPLE,
                                         magnet_text=M91_COPY.replace('{{company}}', 'Blue Hill').replace(
                                             'as a renter', 'as an AI renter'),
                                         changes=[{'from': 'as a renter', 'to': 'as an AI renter',
                                                   'reason': 'logic', 'why': 'x'}])
        out = email1_verify.verify_ingest(run, [write_verify(tmp, rows)], root=tmp)
        got = details(out['report'])
        check('VI an unlisted word in a fix: fix_failed email1:change_unlisted', got.get('p-atrium-l3'),
              ('verify1:fix_failed', 'email1:change_unlisted'))
        check('VI a fix adding "ai": fix_failed email1:says_ai', got.get('p-blue-l2'),
              ('verify1:fix_failed', 'email1:says_ai'))

    with tempfile.TemporaryDirectory() as tmp, no_network():
        rows = fixture_rows()
        row_of(rows, 'p-atrium-l4')['hook_text'] = 'I noticed your townhome at Willow Creek has been up since mid ' \
                                                   'September.'
        row_of(rows, 'p-atrium-l4')['changes'] = [LOGIC, GRAMMAR, {'from': 'Your', 'to': 'I noticed your',
                                                                   'reason': 'logic', 'why': 'x'}]
        run, _vp = written_run(tmp, rows)
        out = email1_verify.verify_ingest(run, [VERIFY_FIX], root=tmp)
        check('VI a pass with an open required fix is fix_failed', details(out['report']).get('p-atrium-l4'),
              ('verify1:fix_failed', 'email1:discovery_verb'))
        check('VI fix_failed balanced', out['report']['balanced'], True)
        check('VI every verify1 stop is registered',
              set(stops(out['report'], 'verify1').values()) <= REASONS['verify1'], True)


def test_shapes() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        run, _vp = written_run(tmp)
        out = email1_verify.verify_ingest(run, [write_verify(tmp, verify_rows()[:4])], root=tmp)
        check('VI a short response: the chunk stops verify1:not_in_response',
              set(stops(out['report'], 'verify1').values()), {'verify1:not_in_response'})
        check('VI not_in_response: nothing verified, people {}', out['verified'], {})
        check('VI not_in_response balanced', out['report']['balanced'], True)

        run, _vp = written_run(tmp)
        long = verify_rows() + [dict(verify_rows()[0], record_id='p-extra')]
        out = email1_verify.verify_ingest(run, [write_verify(tmp, long)], root=tmp)
        check('VI a response one person long: the chunk stops verify1:not_in_response too',
              set(stops(out['report'], 'verify1').values()), {'verify1:not_in_response'})
        check('VI one person long: nothing verified', out['verified'], {})

        run, _vp = written_run(tmp)
        rows = verify_rows()
        rows[0]['verdict'] = 'maybe'
        rows[1]['magnet_text'] = ''
        rows[2]['record_id'] = 'p-nobody'
        rows[4].update(verdict='fix', hook_text=H90_EXAMPLE, magnet_text='x', changes='none')
        out = email1_verify.verify_ingest(run, [write_verify(tmp, rows)], root=tmp)
        got = stops(out['report'], 'verify1')
        check('VI bad verdict: bad_shape', got.get('p-atrium-l4'), 'verify1:bad_shape')
        check('VI a fix with no magnet text: bad_shape', got.get('p-atrium-l3'), 'verify1:bad_shape')
        check('VI a person missing: no_response', got.get('p-blue-l2'), 'verify1:no_response')
        check('VI a fix whose changes is not a list: bad_shape', got.get('p-hire-l3'), 'verify1:bad_shape')

        run, _vp = written_run(tmp)
        out = email1_verify.verify_ingest(run, [], root=tmp)
        check('VI no file: no_response', set(stops(out['report'], 'verify1').values()), {'verify1:no_response'})

        res = prep(tmp)
        email1.ingest(res['run'], [WRITER_FIX], root=tmp)
        out = email1_verify.verify_ingest(res['run'], [VERIFY_FIX], root=tmp)
        check('VI verify-prepare never run: no_response, still balanced',
              (set(stops(out['report'], 'verify1').values()), out['report']['balanced']),
              ({'verify1:no_response'}, True))


def test_verified_file() -> None:
    """§3.8 keys exactly, email_1 = the config frame with the final hook and
    magnet texts (paragraphs kept), {{first_name}} kept, top-level batch
    (F11.10), the run balances (F11.7)."""
    with tempfile.TemporaryDirectory() as tmp, no_network():
        run, _vp = written_run(tmp)
        out = email1_verify.verify_ingest(run, [VERIFY_FIX], root=tmp)
        with open(out['verified_path']) as f:
            doc = json.load(f)
        check('VF path', os.path.basename(out['verified_path']), f'{run.run_id}-email1-verified.json')
        check('VF top-level keys', sorted(doc), ['batch', 'config_version', 'counts', 'people', 'run_id'])
        check('F11.10 top-level batch is the --batch string', doc['batch'], BATCH)
        state = run.load()
        check('VF config_version', doc['config_version'], state['config_version'])
        for rid, row in doc['people'].items():
            s = state['people'][rid]
            check(f'VF {rid} keys exactly', sorted(row), sorted(email1_verify.VERIFIED_KEYS))
            check(f'VF {rid} no batch on the row', 'batch' in row, False)
            check(f'VF {rid} email_1 = frame with the final texts', row['email_1'],
                  'Hi {{first_name}},\n\n' + s['hook_line'] + '\n\n' + s['magnet_line'] + '\n\nBest,\nLuka')
            check(f'VF {rid} the magnet text once', row['email_1'].count(s['magnet_line']), 1)
            check(f'VF {rid} subject is the hook subject', row['subject_1'], s['subject_1'])
            check(f'VF {rid} no dashes', bool(re.search(r'[—–]', row['subject_1'] + row['email_1'])), False)
            check(f'VF {rid} no "ai" beyond the sheet text',
                  len(re.findall(r'(?i)\bai\b', row['email_1'])),
                  len(re.findall(r'(?i)\bai\b', s['magnet_copy'] + s['hook_example'])))
            check(f'VF {rid} one-line note', '\n' in row['verifier_note'], False)
        check('VF note: verdict then reasons', doc['people']['p-blue-l2']['verifier_note'],
              'pass: plain and honest; reads as one email with the offer')
        counts = doc['counts']
        check('F11.7 arrived = verified + stopped',
              (counts['arrived'], counts['verified'] + counts['stopped'], counts['balanced']), (12, 12, True))
        check('F11.7 report balanced', out['report']['balanced'], True)

        rows = fixture_rows()
        for r in rows:
            r['hold'] = 'left the firm'
        run, vp = written_run(tmp, rows, batch='loop-empty')
        check('VF nobody written: 0 verify prompts', vp['prompts'], [])
        out = email1_verify.verify_ingest(run, [], root=tmp)
        with open(out['verified_path']) as f:
            doc = json.load(f)
        check('VF an empty run writes people {}', (doc['people'], doc['batch']), ({}, 'loop-empty'))
        check('VF empty run balanced', out['report']['balanced'], True)

        run, _vp = written_run(tmp, config_path=config(tmp, name='old.yaml',
                                                       frame='Hi {{first_name}},\n\n{{hook}} {{magnet}}\n\nBest,\nLuka'))
        out = email1_verify.verify_ingest(run, [VERIFY_FIX], root=tmp)
        check('VF the frame is the config\'s (one-paragraph frame here)', out['verified']['p-atrium-l4']['email_1'],
              'Hi {{first_name}},\n\n' + H91_EXAMPLE + ' ' + LUKA_M92 + '\n\nBest,\nLuka')


def test_note() -> None:
    """F11.8: one line, '; ' joined, at most 200 characters."""
    note = email1_verify.verifier_note('fix', ['first reason', 'second\nreason on two lines', 'x' * 300])
    check('F11.8 no newline', '\n' in note, False)
    check('F11.8 joined with "; "', note.startswith('fix: first reason; second reason on two lines; xxx'), True)
    check('F11.8 at most 200 characters', len(note) <= 200, True)
    check('F11.8 a pass with no reasons is the verdict', email1_verify.verifier_note('pass', []), 'pass')
    check('verify1 flags registered', {'verify1:fixed', 'email1:company_shortened'} <= FLAGS['verify1'], True)
    # The PRD check's shape: 3 reasons, one holding a newline, through verify-ingest.
    with tempfile.TemporaryDirectory() as tmp, no_network():
        run, _vp = written_run(tmp)
        rows = verify_rows()
        row_of(rows, 'p-blue-l2')['reasons'] = ['plain and honest', 'reads as one email\nwith the offer', 'y' * 300]
        out = email1_verify.verify_ingest(run, [write_verify(tmp, rows)], root=tmp)
        with open(out['verified_path']) as f:
            note = json.load(f)['people']['p-blue-l2']['verifier_note']
        check('F11.8 verify-ingest: one line', '\n' in note, False)
        check('F11.8 verify-ingest: verdict, then the reasons "; " joined',
              note.startswith('pass: plain and honest; reads as one email with the offer; yyy'), True)
        check('F11.8 verify-ingest: at most 200 characters', len(note) <= 200, True)


def test_cli() -> None:
    from . import state as state_mod
    from .__main__ import main as cli

    saved = (state_mod._default_root, email1._default_attio)
    with tempfile.TemporaryDirectory() as tmp, no_network():
        state_mod._default_root = lambda: tmp
        email1._default_attio = FakeAttio
        try:
            buf = io.StringIO()
            with redirect_stdout(buf):
                cli(['email1', 'prepare', '--plan', PLAN, '--batch', BATCH, '--config', config(tmp),
                     '--today', TODAY])
            run_id = buf.getvalue().splitlines()[0].split()[1]
            with redirect_stdout(io.StringIO()):
                cli(['email1', 'ingest', WRITER_FIX, '--run', run_id])
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli(['email1', 'verify-prepare', '--run', run_id])
            out = buf.getvalue().splitlines()
            check('CLI verify-prepare exit 0, run then the prompt',
                  (rc, out[0], out[1].endswith('/prompts/verify1-01.md')), (0, f'run {run_id}', True))
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli(['email1', 'verify-ingest', VERIFY_FIX, '--run', run_id])
            text = buf.getvalue()
            check('CLI verify-ingest exit 0', rc, 0)
            check('CLI verify-ingest names the verified file', f'{run_id}-email1-verified.json' in text, True)
            check('CLI both stages balanced', ('email1  arrived 12  passed 5  stopped 7  BALANCED' in text,
                                               'verify1  arrived 5  passed 4  stopped 1  BALANCED' in text),
                  (True, True))
        finally:
            state_mod._default_root, email1._default_attio = saved


TESTS = [test_verify_prompt, test_verdicts, test_shapes, test_verified_file, test_note, test_cli]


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
    print(f'all email1 verify tests passed ({len(TESTS)} test functions)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
