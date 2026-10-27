"""Offline tests for email1_tables.py: load_rows, pair_table, person_table,
rule_hits and the CLI. `tools.research.email1` (W3's module, built in
parallel) is faked here with a module stub under its own name, so these
tests run before the real email1.py exists and are not coupled to its
regexes.

    PYTHONPATH=. python3 context/process/workflows/batch/test_email1_tables.py
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))
sys.path.insert(0, REPO)

FAILURES: list[str] = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


def load():
    spec = importlib.util.spec_from_file_location('email1_tables', os.path.join(HERE, 'email1_tables.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_check_email1(hook_line, person):
    """A stand-in for tools.research.email1.check_email1: pure, never
    short-circuits, matching the documented signature
    (hook_line, person) -> (line, findings[(code, detail)], flags[(code, detail)])."""
    findings = []
    flags = []
    if '—' in hook_line or '–' in hook_line:
        findings.append(('em_dash', hook_line))
    if '?' in hook_line:
        findings.append(('bad_join', '?'))
    if len(hook_line.split()) > 25:
        findings.append(('too_long', len(hook_line.split())))
    if person.get('_flag_same_shape'):
        flags.append(('email1:same_shape', 'x'))
    return hook_line, findings, flags


def install_fake_email1():
    """Registers tools.research.email1 as a fake module (fresh each call),
    the way a real import of W3's module would resolve, so email1_tables'
    LAZY `from tools.research.email1 import check_email1` finds it."""
    mod = types.ModuleType('tools.research.email1')
    mod.check_email1 = fake_check_email1
    sys.modules['tools.research.email1'] = mod
    # tools.research must exist as a package for the submodule import to work
    if 'tools.research' not in sys.modules:
        pkg = types.ModuleType('tools.research')
        pkg.__path__ = []
        sys.modules['tools.research'] = pkg
    if 'tools' not in sys.modules:
        top = types.ModuleType('tools')
        top.__path__ = []
        sys.modules['tools'] = top


def uninstall_fake_email1():
    sys.modules.pop('tools.research.email1', None)


PERSON_A = {
    'record_id': 'p1', 'campaign_name': 'sales/Leasing/L4/C-suite/11-250/magnet',
    'hook_id': 'H1', 'magnet_id': '24', 'config_version': 'oc-3f9a1c2e7d', 'level': 'L4',
    'company_short': 'Atrium', 'status': 'verified',
    'pair_label': 'H1 Slow listing x 24 Get your listings leased quicker',
    'subject_1': 'leasing at Atrium',
    'frame': 'Hi {{first_name}},\n\n{{hook}} Get your listings leased quicker.\n\nBest,\nLuka',
    'magnet_line': 'Get your listings leased quicker.',
    'email_1': 'Hi {{first_name}},\n\nAtrium has a unit up 45 days. Get your listings leased quicker.\n\nBest,\nLuka',
}
PERSON_B = {
    'record_id': 'p2', 'campaign_name': 'sales/Leasing/L3/Head/11-250/magnet',
    'hook_id': 'H1', 'magnet_id': '24', 'config_version': 'oc-3f9a1c2e7d', 'level': 'L3',
    'company_short': 'Beacon', 'status': 'verified',
    'pair_label': 'H1 Slow listing x 24 Get your listings leased quicker',
    'subject_1': 'leasing at Beacon',
    'frame': 'Hi {{first_name}},\n\n{{hook}} Get your listings leased quicker.\n\nBest,\nLuka',
    'magnet_line': 'Get your listings leased quicker.',
    'email_1': 'Hi {{first_name}},\n\nBeacon has a unit up for 60 days—want to chat?'
               ' Get your listings leased quicker.\n\nBest,\nLuka',
}
PERSON_C_HELD = {
    'record_id': 'p3', 'campaign_name': 'sales/Leasing/L2/Manager/11-250/magnet',
    'hook_id': 'H2', 'magnet_id': '90', 'config_version': 'oc-3f9a1c2e7d', 'level': 'L2',
    'status': 'stopped',
    'pair_label': 'H2 Direct x 90 Walkthrough', 'subject_1': 'leasing at Carver',
    'stop': {'reason': 'email1:held_by_writer', 'detail': 'left the company'},
}
PEOPLE = {'p1': PERSON_A, 'p2': PERSON_B, 'p3': PERSON_C_HELD}


def write_run(root, batch, people, *, date='2026-10-26', config_version=None):
    run_id = f'{date}-{batch}-email1'
    d = os.path.join(root, run_id)
    os.makedirs(d, exist_ok=True)
    doc = {'batch': batch, 'people': people}
    if config_version:
        doc['config_version'] = config_version
    with open(os.path.join(d, 'state.json'), 'w') as f:
        json.dump(doc, f)
    return run_id


def test_load_rows_finds_newest_matching_run():
    et = load()
    with tempfile.TemporaryDirectory() as d:
        write_run(d, 'loop-oct26-b1', {'p0': PERSON_A}, date='2026-10-24')
        newest = write_run(d, 'loop-oct26-b1', PEOPLE, date='2026-10-26')
        write_run(d, 'loop-oct26-b2', {'px': PERSON_A}, date='2026-10-26')  # a different batch: ignored
        run_id, people = et.load_rows(d, 'loop-oct26-b1')
        check('load_rows: picks the newest run directory for this batch', run_id, newest)
        check('load_rows: returns that run\'s people dict', set(people), {'p1', 'p2', 'p3'})
        run_id2, people2 = et.load_rows(d, 'loop-never-ran')
        check('load_rows: no matching run -> (None, {})', (run_id2, people2), (None, {}))


def test_load_rows_skips_unreadable_and_non_dict():
    et = load()
    with tempfile.TemporaryDirectory() as d:
        bad = os.path.join(d, '2026-10-20-loop-x-email1')
        os.makedirs(bad)
        with open(os.path.join(bad, 'state.json'), 'w') as f:
            f.write('{not json')
        good = write_run(d, 'loop-x', {'p1': PERSON_A}, date='2026-10-25')
        run_id, people = et.load_rows(d, 'loop-x')
        check('load_rows: an unreadable run is skipped, the next match used', (run_id, set(people)),
              (good, {'p1'}))
        no_dir = os.path.join(d, 'empty')
        os.makedirs(no_dir)
        run_id3, people3 = et.load_rows(no_dir, 'whatever')
        check('load_rows: an empty root -> (None, {})', (run_id3, people3), (None, {}))
        run_id4, people4 = et.load_rows(os.path.join(d, 'does-not-exist'), 'whatever')
        check('load_rows: a missing root -> (None, {}), never raises', (run_id4, people4), (None, {}))


def test_pair_table():
    et = load()
    out = et.pair_table(PEOPLE)
    lines = out.splitlines()
    check('pair_table: header', lines[0], '| Hook | Magnet | L4 | L3 | L2 | L1 | Total |')
    check('pair_table: H1x24 row: p1 is L4, p2 is L3, both verified', lines[2], '| H1 | 24 | 1 | 1 | 0 | 0 | 2 |')
    check('pair_table: p3 (status stopped) is never in the pair rows, only Held',
          any('H2' in l for l in lines), False)
    check('pair_table: Held before review line counts p3 by its stop reason',
          lines[-1], 'Held before review: 1 (email1:held_by_writer 1)')
    check('pair_table: empty input', et.pair_table({}).splitlines()[2], '| (none) | (none) | 0 | 0 | 0 | 0 | 0 |')
    check('pair_table: a verified row missing hook/magnet ids still counts, as "?"',
          et.pair_table({'x': {'status': 'verified'}}).splitlines()[2], '| ? | ? | 0 | 0 | 0 | 0 | 0 |')
    check('pair_table: a verified row with no matching LEVELS token counts in Total only',
          et.pair_table({'x': {'status': 'verified', 'hook_id': 'H9', 'magnet_id': '1'}}).splitlines()[2],
          '| H9 | 1 | 0 | 0 | 0 | 0 | 0 |')


def test_config_line():
    et = load()
    check('_config_line: the common version, no mismatch', et._config_line(PEOPLE),
          'Config: outreach copy oc-3f9a1c2e7d')
    check('_config_line: no rows with a version', et._config_line({'x': {}}), 'Config: outreach copy (unknown)')
    mixed = {'a': {'config_version': 'oc-aaa'}, 'b': {'config_version': 'oc-bbb'}}
    check('_config_line: two distinct versions -> !!! and the mixed counts', et._config_line(mixed),
          'Config: outreach copy !!! mixed versions: oc-aaa 1, oc-bbb 1')


def test_person_table():
    et = load()
    out = et.person_table(PEOPLE)
    check('person_table: header', out.splitlines()[0], '| Record | Campaign | Pair | Subject |')
    check('person_table: one row per person, sorted by record id', len(out.splitlines()), 1 + 1 + 3)
    check('person_table: p1 row carries campaign, pair and subject',
          [l for l in out.splitlines() if l.startswith('| p1 ')],
          ['| p1 | sales/Leasing/L4/C-suite/11-250/magnet | H1 Slow listing x 24 Get your listings leased '
           'quicker | leasing at Atrium |'])


def test_hook_line_extraction_from_frame():
    et = load()
    check('hook line pulled back out of email_1 using frame', et._hook_line_of(PERSON_A),
          'Atrium has a unit up 45 days.')
    check('frame with no {{hook}} placeholder: falls back to the whole email_1',
          et._hook_line_of({'frame': 'no placeholder here', 'email_1': 'the whole thing'}), 'the whole thing')
    check('email_1 that does not line up with frame (hand-edited after verify): falls back',
          et._hook_line_of({'frame': 'Hi {{first_name}},\n\n{{hook}} tail.', 'email_1': 'totally different'}),
          'totally different')


def test_magnet_altered():
    et = load()
    check('magnet verbatim in email_1: not altered', et._magnet_altered(PERSON_A), False)
    altered = dict(PERSON_A, email_1='Hi {{first_name}},\n\nAtrium has a unit up 45 days. Call us today.\n\nBest,\nLuka')
    check('magnet line missing from email_1: altered', et._magnet_altered(altered), True)
    check('no magnet_line on the row: never flagged', et._magnet_altered({'email_1': 'anything'}), False)


def test_subject_mismatch():
    et = load()
    check('p1/p2 share H1, same subject shape once their own company is removed: no mismatch',
          et._subject_mismatch(PEOPLE), set())
    outlier = dict(PEOPLE, p2=dict(PERSON_B, subject_1='a totally different subject'))
    check('an outlier subject against its hook_id peers is flagged', et._subject_mismatch(outlier), {'p2'})
    check('a hook_id with only one verified person is never flagged (no peer to compare)',
          et._subject_mismatch({'p1': PERSON_A}), set())


def test_subject_exact():
    """_subject_exact (ORC-CC, F11.3's canonical check: subject_1 != the
    hook subject filled), the check the peer-majority heuristic can't do:
    a lone verified person on a hook, or a whole hook_id wrong the same
    way, both of which _subject_mismatch lets through as 0 (verifier
    finding, 2026-10-27)."""
    et = load()
    p1_tpl = dict(PERSON_A, hook={'subject': 'leasing at {{company}}'})
    check('matches its hook.subject filled with this person\'s own company: no mismatch',
          et._subject_exact(p1_tpl), False)
    p1_bad = dict(p1_tpl, subject_1='something totally different')
    check('one verified person, subject wrong (the H91 single-person case): IS flagged '
          '(no peer needed)', et._subject_exact(p1_bad), True)
    check('no hook dict at all on the row: can\'t tell -> None (fall back)',
          et._subject_exact(PERSON_A), None)
    check('hook dict present but no subject template: can\'t tell -> None',
          et._subject_exact(dict(PERSON_A, hook={'name': 'Slow listing'})), None)
    needs_listing = dict(PERSON_A, hook={'subject': 'leasing at {{company}}, {{listing_name}}'})
    check('hook.subject needs {{listing_name}} and this person has none: fill raises -> '
          'can\'t tell -> None (fall back), never a false mismatch',
          et._subject_exact(needs_listing), None)
    with_listing = dict(needs_listing, values={'listing_name': '234 Happy Day Rd'},
                         subject_1='leasing at Atrium, 234 Happy Day Rd')
    check('hook.subject needing {{listing_name}} IS checked once the person has one',
          et._subject_exact(with_listing), False)


def test_rule_hits_prefers_subject_exact_over_the_peer_heuristic():
    """The verifier's exact failure scenario (2026-10-27): a hook wrong the
    same way for every person on it, or wrong with only one verified
    person on it, both of which the peer-majority heuristic alone reports
    as 0 hits. rule_hits must use _subject_exact first and only fall back
    to the heuristic for rows it can't evaluate."""
    et = load()
    install_fake_email1()
    try:
        tpl = {'subject': 'leasing at {{company}}'}
        single = {'h91': dict(PERSON_A, record_id='h91', hook_id='H91', hook=tpl,
                              subject_1='something totally different')}
        check('H91, one verified person, wrong subject: rule_hits catches it (was 0 before the fix)',
              et.rule_hits(single)['subject_mismatch'], 1)
        same_wrong_way = {
            'h91a': dict(PERSON_A, record_id='h91a', hook_id='H91', hook=tpl,
                         subject_1='something totally different'),
            'h91b': dict(PERSON_B, record_id='h91b', hook_id='H91', hook=tpl,
                         subject_1='something totally different'),
        }
        check('H91, two verified people, both wrong the SAME way (the peer heuristic\'s blind '
              'spot: no peer disagrees): rule_hits catches both (was 0 before the fix)',
              et.rule_hits(same_wrong_way)['subject_mismatch'], 2)
        clean = {'h91a': dict(PERSON_A, record_id='h91a', hook_id='H91', hook=tpl),
                 'h91b': dict(PERSON_B, record_id='h91b', hook_id='H91', hook=tpl)}
        check('H91, two verified people, both correctly filled: 0 mismatch',
              et.rule_hits(clean)['subject_mismatch'], 0)
        # mixed: one row carries hook.subject (checked exactly), one doesn't (falls back to the
        # heuristic within its own subset) -- the exact check never starves the fallback of rows
        # it still needs to compare against, and vice versa.
        mixed = {'p1': dict(PERSON_A, hook=tpl), 'p2': PERSON_B}
        check('mixed rows (one with hook.subject, one without): no crash, exact row still clean',
              et.rule_hits(mixed)['subject_mismatch'], 0)
    finally:
        uninstall_fake_email1()


def test_rule_hits_calls_check_email1_and_skips_held():
    et = load()
    install_fake_email1()
    try:
        hits = et.rule_hits(PEOPLE)
        check('rule_hits: a held/stopped person is skipped and counted separately',
              (hits['people'], hits['stopped']), (2, 1))
        check('rule_hits: p2\'s em dash and ? both counted (fake_check_email1)',
              (hits['findings'].get('em_dash'), hits['findings'].get('bad_join')), (1, 1))
        check('rule_hits: no findings on p1\'s clean line', hits['findings'].get('too_long'), None)
        check('rule_hits: magnet line verbatim for both verified people: 0 altered', hits['magnet_altered'], 0)
        check('rule_hits: subjects match their hook_id peers: 0 mismatch', hits['subject_mismatch'], 0)
        check('rule_hits: flags come from the same pure check, never a copy',
              et.rule_hits({'x': {'status': 'verified', '_flag_same_shape': True,
                                  'frame': 'Hi\n\n{{hook}} y', 'email_1': 'Hi\n\nz y'}})['flags'],
              {'email1:same_shape': 1})
        altered_people = {'p1': dict(PERSON_A, email_1='Hi {{first_name}},\n\nno magnet here.\n\nBest,\nLuka'),
                           'p2': PERSON_B}
        check('rule_hits: an altered magnet line is counted', et.rule_hits(altered_people)['magnet_altered'], 1)
    finally:
        uninstall_fake_email1()


def test_rule_line_zero_and_nonzero():
    et = load()
    install_fake_email1()
    try:
        clean = {'people': 1, 'stopped': 0, 'findings': {}, 'flags': {}, 'magnet_altered': 0, 'subject_mismatch': 0}
        check('_rule_line: a clean run prints the exact "0 hits" string', et._rule_line(clean), 'Email 1 rules: 0 hits')
        dirty = {'people': 1, 'stopped': 0, 'findings': {'em_dash': 1}, 'flags': {}, 'magnet_altered': 1,
                 'subject_mismatch': 0}
        check('_rule_line: a dirty run names the total and every category', et._rule_line(dirty),
              'Email 1 rules: 2 hits; findings em_dash 1; flags none; magnet_altered 1; subject_mismatch 0')
    finally:
        uninstall_fake_email1()


def test_rule_hits_is_lazy_about_email1_module():
    """email1_tables never imports tools.research.email1 at module load:
    loading the module (and calling every other function) must not require
    it to exist.

    Order-independent (2026-10-27): this must raise ImportError whether run
    alone or inside the suite, and whether or not the real tools/research/
    email1.py exists on disk. uninstall_fake_email1() alone is not enough:
    once the real module is merged, run alone it finds the real file
    through the untouched 'tools'/'tools.research' packages (no ImportError,
    test silently passes only because an earlier test's leftover fake
    'tools.research' with __path__ [] happened to still be in sys.modules).
    So this test shadows 'tools' and 'tools.research' itself with empty
    namespace packages that no email1.py can live under, then restores
    whatever was in sys.modules before it ran."""
    et = load()
    saved = {name: sys.modules.pop(name, None) for name in ('tools.research.email1', 'tools.research', 'tools')}
    for name in ('tools', 'tools.research'):
        pkg = types.ModuleType(name)
        pkg.__path__ = []
        sys.modules[name] = pkg
    try:
        check('pair_table/person_table/load_rows need no email1 import',
              (bool(et.pair_table(PEOPLE)), bool(et.person_table(PEOPLE))), (True, True))
        raised = False
        try:
            et.rule_hits({'p1': PERSON_A})
        except ImportError:
            raised = True
        check('rule_hits without the real or fake email1 module: raises ImportError (not swallowed, not a crash '
              'somewhere stranger)', raised, True)
    finally:
        for name in ('tools.research.email1', 'tools.research', 'tools'):
            sys.modules.pop(name, None)
        for name, mod in saved.items():
            if mod is not None:
                sys.modules[name] = mod


def test_cli_exit_1_when_no_run():
    et = load()
    buf = io.StringIO()
    with tempfile.TemporaryDirectory() as d:
        with redirect_stdout(buf):
            code = et.main(['--batch', 'loop-never-ran', '--runs-dir', d])
    check('CLI: no run -> exit 1', code, 1)
    check('CLI: no run -> the exact message', buf.getvalue().strip(), 'no email1 run for loop-never-ran')


def test_cli_prints_config_tables_and_rule_line():
    et = load()
    install_fake_email1()
    try:
        with tempfile.TemporaryDirectory() as d:
            write_run(d, 'loop-oct26-b1', PEOPLE, date='2026-10-26')
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = et.main(['--batch', 'loop-oct26-b1', '--runs-dir', d])
        out = buf.getvalue()
        check('CLI: exit 0', code, 0)
        check('CLI: the Config line', out.splitlines()[0], 'Config: outreach copy oc-3f9a1c2e7d')
        check('CLI: the hook x magnet table header is present',
              '| Hook | Magnet | L4 | L3 | L2 | L1 | Total |' in out, True)
        check('CLI: the Held before review line is present', 'Held before review:' in out, True)
        check('CLI: the person table header is present', '| Record | Campaign | Pair | Subject |' in out, True)
        check('CLI: the Email 1 rules line prints the hit total', 'Email 1 rules:' in out, True)
    finally:
        uninstall_fake_email1()


def test_cli_matches_subprocess_run():
    """The CLI exactly as batch-to-review-v5.js's finish step invokes it:
    PYTHONPATH=. python3 context/process/workflows/batch/email1_tables.py --batch <batch>,
    from the repo root, with the script at its real nested path (so its own
    REPO/sys.path computation, not just --runs-dir, is exercised)."""
    with tempfile.TemporaryDirectory() as fake_repo:
        batch_dir = os.path.join(fake_repo, 'context', 'process', 'workflows', 'batch')
        os.makedirs(batch_dir)
        shutil.copy(os.path.join(HERE, 'email1_tables.py'), os.path.join(batch_dir, 'email1_tables.py'))
        runs_dir = os.path.join(fake_repo, 'tools', 'research', 'runs')
        os.makedirs(runs_dir)
        write_run(runs_dir, 'loop-oct26-b1', {'p1': dict(PERSON_A)}, date='2026-10-26')
        tr_dir = os.path.join(fake_repo, 'tools', 'research')
        ing_dir = os.path.join(fake_repo, 'tools', 'ingest')
        os.makedirs(ing_dir)
        for pkg_dir in (os.path.join(fake_repo, 'tools'), tr_dir, ing_dir):
            with open(os.path.join(pkg_dir, '__init__.py'), 'w'):
                pass
        with open(os.path.join(tr_dir, 'email1.py'), 'w') as f:
            f.write('def check_email1(hook_line, person):\n    return hook_line, [], []\n')
        # email1_tables imports tools.ingest.outreach_copy at module load (it's stable, already
        # built, never W3's parallel module): the fake repo needs the real file too.
        shutil.copy(os.path.join(REPO, 'tools', 'ingest', 'outreach_copy.py'), os.path.join(ing_dir, 'outreach_copy.py'))
        script = os.path.join(batch_dir, 'email1_tables.py')
        env = dict(os.environ, PYTHONPATH='.')
        p = subprocess.run([sys.executable, script, '--batch', 'loop-oct26-b1'], cwd=fake_repo, env=env,
                           capture_output=True, text=True, timeout=30)
        check('subprocess CLI: exit 0', (p.returncode, p.stderr[-300:]), (0, ''))
        check('subprocess CLI: Config line printed', p.stdout.splitlines()[:1], ['Config: outreach copy oc-3f9a1c2e7d'])
        p2 = subprocess.run([sys.executable, script, '--batch', 'no-such-batch'], cwd=fake_repo, env=env,
                            capture_output=True, text=True, timeout=30)
        check('subprocess CLI: exit 1 for a batch with no run', (p2.returncode, p2.stdout.strip()),
              (1, 'no email1 run for no-such-batch'))
        p3 = subprocess.run([sys.executable, script, 'loop-oct26-b1'], cwd=fake_repo, env=env,
                            capture_output=True, text=True, timeout=30)
        check('subprocess CLI: a positional batch (the old contract) is refused, exit 2', p3.returncode, 2)


TESTS = [test_load_rows_finds_newest_matching_run, test_load_rows_skips_unreadable_and_non_dict,
         test_pair_table, test_config_line, test_person_table, test_hook_line_extraction_from_frame,
         test_magnet_altered, test_subject_mismatch, test_subject_exact,
         test_rule_hits_calls_check_email1_and_skips_held,
         test_rule_hits_prefers_subject_exact_over_the_peer_heuristic, test_rule_line_zero_and_nonzero,
         test_rule_hits_is_lazy_about_email1_module,
         test_cli_exit_1_when_no_run, test_cli_prints_config_tables_and_rule_line,
         test_cli_matches_subprocess_run]

if __name__ == '__main__':
    for t in TESTS:
        print(t.__name__)
        t()
    print(f'{len(FAILURES)} FAILED' if FAILURES else 'all email1_tables tests passed')
    sys.exit(1 if FAILURES else 0)
