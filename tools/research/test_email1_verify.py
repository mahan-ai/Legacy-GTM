"""
Tests for the sales email 1 verifier stage (email1_verify.py, WV-2; PRD
F11.5 to F11.8, F11.10). Builds on test_email1's fixtures and harness: the
final plan, the facts, the writer response, a builder-made config, a fake
Attio. Plus fixtures/email1/responses/verify1-01.json.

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
from .test_email1 import (BATCH, FIX, PLAN, TODAY, WRITTEN, FakeAttio, config, fixture_rows, no_network,
                          prep, stage_of, stops)

FAILURES: list[str] = []
VERIFY_FIX = os.path.join(FIX, 'responses', 'verify1-01.json')
WRITER_FIX = os.path.join(FIX, 'responses', 'email1-01.json')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


def written_run(tmp: str, **kw):
    """prepare + the fixture writer response + verify-prepare."""
    res = prep(tmp, **kw)
    email1.ingest(res['run'], [WRITER_FIX], root=tmp)
    vp = email1_verify.verify_prepare(res['run'], root=tmp)
    return res['run'], vp


def verify_rows() -> list:
    with open(VERIFY_FIX) as f:
        return json.load(f)['people']


def write_verify(tmp: str, people: list, n: int = 1, name: str | None = None) -> str:
    path = os.path.join(tmp, name or f'verify1-{n:02d}.json')
    with open(path, 'w') as f:
        json.dump({'stage': 'verify1', 'prompt_n': n, 'people': people}, f)
    return path


def flags_of(report: dict) -> list[tuple[str, str]]:
    return [(f['id'], f['reason']) for f in stage_of(report, 'verify1')['flags']]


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
                       '6 of 19 past sales repliers took us for a renter', 'applying for the job',
                       'Never pass while a required fix is still open', 'rewrite ONLY the hook line',
                       'Always give your reasons, also on a pass'):
            check(f'VP task says {needle!r}', needle in text, True)
        check('VP schema has stage and prompt_n, no batch',
              ('"stage": "verify1", "prompt_n": 1' in text, '"batch"' in text), (True, False))
        state = run.load()['people']
        p = state['p-atrium-l4']
        check('VP the whole email as it will arrive',
              f"> {p['hook_line']} {p['magnet_line']}" in text and f"> Subject: {p['subject_1']}" in text, True)
        check('VP required fixes: none on a clean line', '- required fixes: none' in text, True)
        check('VP count assertion', 'exactly 5 entries' in text, True)
        check('VP response path', f"Write the JSON to: {run.response_path('verify1', 1)}" in text, True)

    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        rows = fixture_rows()
        rows[0]['hook_line'] = 'I noticed an AI tool for 1420 Maple Ave.'
        path = os.path.join(tmp, 'email1-01.json')
        with open(path, 'w') as f:
            json.dump({'prompt_n': 1, 'people': rows}, f)
        email1.ingest(res['run'], [path], root=tmp)
        vp = email1_verify.verify_prepare(res['run'], root=tmp)
        with open(vp['prompts'][0]) as f:
            text = f.read()
        check('VP a writer finding is listed as a required fix',
              '- required fixes:\n  - email1:says_ai:' in text or '  - email1:says_ai:' in text, True)


def test_verdicts() -> None:
    with tempfile.TemporaryDirectory() as tmp, no_network():
        run, _vp = written_run(tmp)
        out = email1_verify.verify_ingest(run, [VERIFY_FIX], root=tmp)
        check('VI no error', out['error'], None)
        check('VI pass and fix verified', sorted(out['verified']),
              sorted(['p-atrium-l4', 'p-atrium-l3', 'p-blue-l2', 'p-hire-l3']))
        check('VI hold stops verify1:hold', stops(out['report'], 'verify1'), {'p-oak-l1': 'verify1:hold'})
        check('VI a clean fix is flagged verify1:fixed',
              [r for r, c in flags_of(out['report']) if c == 'verify1:fixed'], ['p-atrium-l3'])
        fixed = out['verified']['p-atrium-l3']['email_1']
        check('VI the fix replaced the hook line',
              fixed.startswith('Hi {{first_name}},\n\nI run a company that answers leasing calls, so this'), True)
        check('VI balanced', out['report']['balanced'], True)
        state = run.load()['people']
        check('VI statuses', {r: state[r]['status'] for r in WRITTEN},
              {'p-atrium-l4': 'verified', 'p-atrium-l3': 'verified', 'p-blue-l2': 'verified',
               'p-oak-l1': 'stopped', 'p-hire-l3': 'verified'})

        run, _vp = written_run(tmp)
        rows = verify_rows()
        rows[1]['hook_line'] = 'I run an AI company that answers leasing calls, so this is a cold email.'
        rows[2] = {'record_id': 'p-blue-l2', 'verdict': 'fix', 'reasons': ['tighter'],
                   'hook_line': 'I noticed you, and I answer leasing calls.'}
        out = email1_verify.verify_ingest(run, [write_verify(tmp, rows)], root=tmp)
        detail = {s['id']: (s['reason'], s['detail']) for s in stage_of(out['report'], 'verify1')['stopped']}
        check('VI a fix saying AI: verify1:fix_failed email1:says_ai', detail.get('p-atrium-l3'),
              ('verify1:fix_failed', 'email1:says_ai'))
        check('VI a fix with a discovery verb fails too', detail.get('p-blue-l2'),
              ('verify1:fix_failed', 'email1:discovery_verb'))

    with tempfile.TemporaryDirectory() as tmp, no_network():
        res = prep(tmp)
        rows = fixture_rows()
        rows[0]['hook_line'] = 'I noticed 1420 Maple Ave has been up 36 days, and I answer leasing calls.'
        path = os.path.join(tmp, 'email1-01.json')
        with open(path, 'w') as f:
            json.dump({'prompt_n': 1, 'people': rows}, f)
        email1.ingest(res['run'], [path], root=tmp)
        email1_verify.verify_prepare(res['run'], root=tmp)
        out = email1_verify.verify_ingest(res['run'], [VERIFY_FIX], root=tmp)
        detail = {s['id']: (s['reason'], s['detail']) for s in stage_of(out['report'], 'verify1')['stopped']}
        check('VI a pass with an open required fix is fix_failed', detail.get('p-atrium-l4'),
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
        rows[1]['hook_line'] = ''
        rows[2]['record_id'] = 'p-nobody'
        out = email1_verify.verify_ingest(run, [write_verify(tmp, rows)], root=tmp)
        got = stops(out['report'], 'verify1')
        check('VI bad verdict: bad_shape', got.get('p-atrium-l4'), 'verify1:bad_shape')
        check('VI a fix with no line: bad_shape', got.get('p-atrium-l3'), 'verify1:bad_shape')
        check('VI a person missing: no_response', got.get('p-blue-l2'), 'verify1:no_response')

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
    """§3.8 keys exactly, the magnet line verbatim, {{first_name}} kept,
    top-level batch (F11.10), the run balances (F11.7)."""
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
            check(f'VF {rid} magnet line once, verbatim', row['email_1'].count(s['magnet_line']), 1)
            check(f'VF {rid} greeting keeps {{{{first_name}}}}', row['email_1'].startswith('Hi {{first_name}},\n\n'),
                  True)
            check(f'VF {rid} frame', row['email_1'].endswith(s['magnet_line'] + '\n\nBest,\nLuka'), True)
            check(f'VF {rid} subject is the hook subject', row['subject_1'], s['subject_1'])
            check(f'VF {rid} no ai, no dashes', bool(re.search(r'(?i)\bai\b|[—–]',
                                                                row['subject_1'] + row['email_1'])), False)
            check(f'VF {rid} one-line note', '\n' in row['verifier_note'], False)
        check('VF note: verdict then reasons', doc['people']['p-blue-l2']['verifier_note'],
              'pass: plain and honest; reads as one email with the offer')
        counts = doc['counts']
        check('F11.7 arrived = verified + stopped',
              (counts['arrived'], counts['verified'] + counts['stopped'], counts['balanced']), (12, 12, True))
        check('F11.7 report balanced', out['report']['balanced'], True)

        res = prep(tmp, batch='loop-empty')
        rows = fixture_rows()
        for r in rows:
            r['hold'] = 'left the firm'
        path = os.path.join(tmp, 'email1-01.json')
        with open(path, 'w') as f:
            json.dump({'prompt_n': 1, 'people': rows}, f)
        email1.ingest(res['run'], [path], root=tmp)
        vp = email1_verify.verify_prepare(res['run'], root=tmp)
        check('VF nobody written: 0 verify prompts', vp['prompts'], [])
        out = email1_verify.verify_ingest(res['run'], [], root=tmp)
        with open(out['verified_path']) as f:
            doc = json.load(f)
        check('VF an empty run writes people {}', (doc['people'], doc['batch']), ({}, 'loop-empty'))
        check('VF empty run balanced', out['report']['balanced'], True)


def test_note() -> None:
    """F11.8: one line, '; ' joined, at most 200 characters."""
    note = email1_verify.verifier_note('fix', ['first reason', 'second\nreason on two lines', 'x' * 300])
    check('F11.8 no newline', '\n' in note, False)
    check('F11.8 joined with "; "', note.startswith('fix: first reason; second reason on two lines; xxx'), True)
    check('F11.8 at most 200 characters', len(note) <= 200, True)
    check('F11.8 a pass with no reasons is the verdict', email1_verify.verifier_note('pass', []), 'pass')
    check('verify1 flags registered', {'verify1:fixed', 'email1:long_email'} <= FLAGS['verify1'], True)
    # The PRD check's shape: 3 reasons, one holding a newline, through verify-ingest.
    with tempfile.TemporaryDirectory() as tmp, no_network():
        run, _vp = written_run(tmp)
        rows = verify_rows()
        blue = next(r for r in rows if r['record_id'] == 'p-blue-l2')
        blue['reasons'] = ['plain and honest', 'reads as one email\nwith the offer', 'y' * 300]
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
