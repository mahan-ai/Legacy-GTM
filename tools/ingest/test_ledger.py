"""
Tests for the law library itself. No network, no ingest imports (test_ingest.py
imports this module, so importing it back would be a cycle), no writes outside
a tempfile.TemporaryDirectory():

    python3 -m tools.ingest.test_ledger

Every case is either a rule from context/process/e2e-tests.md made checkable,
or a shape check on the closed vocabulary in reasons.py.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass

from .ledger import Ledger, LedgerError, Stage, row_id
from .reasons import DISPATCH_STAGES, FLAGS, INGEST_STAGES, REASONS
from .report import write_report

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def raises(fn) -> str | None:
    """Runs fn(); returns the LedgerError message, or None if it didn't raise."""
    try:
        fn()
    except LedgerError as e:
        return str(e)
    return None


@dataclass
class _Obj:
    ledger_id: str


# --------------------------------------------------------------- the law

def test_ledger_law() -> None:
    # balance holds on a clean stage: everyone who arrives either passes or
    # stops, nothing left hanging.
    stage = Stage('clean', REASONS['clean'])
    stage.arrive(['a', 'b', 'c'])
    stage.pass_on('a')
    stage.pass_on('b')
    stage.stop('c', 'clean:missing_name')
    check("balance holds", stage.balance(), None)
    check("to_dict stopped keeps the row, not a tally",
          stage.to_dict()['stopped'],
          [{'id': 'c', 'reason': 'clean:missing_name', 'detail': ''}])

    # arrived != passed + stopped: message names the count and the unaccounted id.
    unbalanced = Stage('clean', REASONS['clean'])
    unbalanced.arrive(['a', 'b'])
    unbalanced.pass_on('a')
    msg = raises(unbalanced.balance)
    check("unbalanced raises", msg is not None, True)
    check("unbalanced names the counts", ('arrived 2' in msg and 'passed 1' in msg), True)
    check("unbalanced names the unaccounted id", 'b' in msg, True)

    # a single str is one row, not an iterable of chars.
    str_stage = Stage('clean', REASONS['clean'])
    str_stage.arrive('only-one-row')
    check("str arrive is one row", len(str_stage._arrived), 1)
    str_stage.pass_on('only-one-row')
    check("balances after a single str arrival", str_stage.balance(), None)

    # arriving the same id twice raises.
    dup = Stage('clean', REASONS['clean'])
    dup.arrive('x')
    check("re-arriving raises",
          raises(lambda: dup.arrive('x')) is not None, True)

    # pass_on then stop on the same row raises ("appears twice").
    two_fates = Stage('clean', REASONS['clean'])
    two_fates.arrive('y')
    two_fates.pass_on('y')
    msg = raises(lambda: two_fates.stop('y', 'clean:missing_name'))
    check("pass_on then stop raises", msg is not None, True)
    check("pass_on then stop names it twice", 'twice' in msg, True)

    # pass_on twice raises.
    twice = Stage('clean', REASONS['clean'])
    twice.arrive('z')
    twice.pass_on('z')
    check("pass_on twice raises",
          raises(lambda: twice.pass_on('z')) is not None, True)

    # deciding a row that never arrived raises, for both pass_on and stop.
    ghost = Stage('clean', REASONS['clean'])
    check("pass_on of a ghost raises",
          raises(lambda: ghost.pass_on('ghost')) is not None, True)
    check("stop of a ghost raises",
          raises(lambda: ghost.stop('ghost', 'clean:missing_name')) is not None, True)

    # a reason valid for another stage raises here.
    wrong_stage = Stage('write', REASONS['write'])
    wrong_stage.arrive('w')
    msg = raises(lambda: wrong_stage.stop('w', 'gate:size'))
    check("reason from another stage raises", msg is not None, True)
    check("names the closed list", 'closed reason list' in msg, True)

    # empty / None reason raises with the exact "no reason" message.
    no_reason = Stage('write', REASONS['write'])
    no_reason.arrive('n')
    check("empty reason raises",
          raises(lambda: no_reason.stop('n', '')), 'no reason is not a reason')
    no_reason2 = Stage('write', REASONS['write'])
    no_reason2.arrive('n2')
    check("None reason raises",
          raises(lambda: no_reason2.stop('n2', None)), 'no reason is not a reason')

    # flag() never changes balance and rejects an unknown flag. Scratch
    # vocabularies, on purpose: since WP6b the real `screen` stage only
    # flags (a suppressed row is written, then stopped at `queue`), so its
    # REASONS entry is empty and this test must not lean on it.
    flagged = Stage('screen', frozenset({'screen:scratch_stop'}),
                    frozenset({'gate:new_company', 'gate:size_unknown'}))
    flagged.arrive(['p', 'q'])
    flagged.pass_on('p')
    flagged.stop('q', 'screen:scratch_stop')
    flagged.flag('p', 'gate:new_company')
    flagged.flag('p', 'gate:size_unknown')  # a row may carry several flags
    check("flag does not affect balance", flagged.balance(), None)
    check("flag does not touch stopped count", len(flagged.to_dict()['stopped']), 1)
    check("flag is recorded", len(flagged.to_dict()['flags']), 2)
    check("unknown flag raises",
          raises(lambda: flagged.flag('p', 'not-a-flag')) is not None, True)
    check("flag on a stage with no vocabulary raises",
          raises(lambda: flagged.flag('p', 'clean:missing_name')) is not None, True)

    # row_id: str, an object with ledger_id, an Attio-shaped dict, and the
    # unidentifiable case.
    check("row_id of a str", row_id('abc'), 'abc')
    check("row_id of a ledger_id object", row_id(_Obj('obj-1')), 'obj-1')
    check("row_id of an Attio-shaped dict",
          row_id({'id': {'record_id': 'rec-9', 'object_id': 'people'}}), 'rec-9')
    try:
        row_id(12345)
        FAILURES.append("row_id(12345) should have raised LedgerError")
    except LedgerError as e:
        check("unidentifiable row names the type", 'int' in str(e), True)

    # Ledger: stage() memoizes, an unknown stage with a vocabulary raises,
    # balance()/balanced() roll every stage up, render() names stage + reasons.
    ledger = Ledger('demo', vocabulary=REASONS, flag_vocabulary=FLAGS)
    clean = ledger.stage('clean')
    check("stage() memoizes", ledger.stage('clean') is clean, True)
    check("unknown stage with a vocabulary raises",
          raises(lambda: ledger.stage('not-a-real-stage')) is not None, True)

    clean.arrive(['r1', 'r2', 'r3'])
    clean.pass_on('r1')
    clean.stop('r2', 'clean:role_account')
    clean.stop('r3', 'clean:no_identifiers')
    check("ledger balanced() true when every stage balances", ledger.balanced(), True)

    screen = ledger.stage('screen')
    screen.arrive('s1')  # left hanging on purpose
    check("ledger balanced() false when one stage doesn't", ledger.balanced(), False)
    msg = raises(ledger.balance)
    check("ledger.balance names the failing stage", 'screen' in msg, True)

    rendered = ledger.render()
    check("render names the stage", 'clean' in rendered, True)
    check("render names the reason codes",
          ('clean:role_account' in rendered and 'clean:no_identifiers' in rendered), True)

    to_dict = ledger.to_dict()
    check("to_dict is stage-ordered", [d['name'] for d in to_dict], ['clean', 'screen'])


# --------------------------------------------------------------- vocabulary

def test_vocabulary_shape() -> None:
    code_pattern = re.compile(r'^[a-z_]+:[a-z0-9_]+$')

    all_stage_keys = set(INGEST_STAGES) | set(DISPATCH_STAGES)
    check("REASONS keys are exactly the known stages",
          set(REASONS.keys()) == all_stage_keys, True)
    check("FLAGS keys are exactly the known stages",
          set(FLAGS.keys()) == all_stage_keys, True)

    reason_codes: list[str] = []
    for codes in REASONS.values():
        reason_codes.extend(codes)
    bad_shape = [c for c in reason_codes if not code_pattern.match(c)]
    check("every reason code matches the shape", bad_shape, [])
    check("every reason code is globally unique",
          len(reason_codes) == len(set(reason_codes)), True)

    flag_codes: list[str] = []
    for codes in FLAGS.values():
        flag_codes.extend(codes)
    bad_flag_shape = [c for c in flag_codes if not code_pattern.match(c)]
    check("every flag code matches the shape", bad_flag_shape, [])
    check("every flag code is globally unique",
          len(flag_codes) == len(set(flag_codes)), True)


# ------------------------------------------------------------------- report

@contextlib.contextmanager
def _tempdir():
    with tempfile.TemporaryDirectory() as d:
        yield d


def test_report_file() -> None:
    with _tempdir() as d:
        ledger = Ledger('demo', vocabulary=REASONS, flag_vocabulary=FLAGS)
        clean = ledger.stage('clean')
        clean.arrive(['a', 'b'])
        clean.pass_on('a')
        clean.stop('b', 'clean:role_account', detail='info@acme.com')

        path, report = write_report(
            tool='demo', label='Smoke Test!! Run', ledger=ledger,
            started='2026-09-14T10:00:00Z', ended='2026-09-14T10:00:05Z',
            cost={'apify_usd': 0.1}, applied=False, directory=d,
        )
        check("write_report returns a path", path is not None, True)
        check("filename is date + slugified label",
              os.path.basename(path), '2026-09-14-smoke-test-run.json')

        with open(path) as f:
            parsed = json.load(f)
        for field in ('tool', 'run_id', 'started', 'ended', 'stages', 'cost',
                      'timings', 'balanced'):
            check(f"report carries {field}", field in parsed, True)
        check("run_id is the filename stem", parsed['run_id'], '2026-09-14-smoke-test-run')
        check("balanced ledger reports true", parsed['balanced'], True)
        check("stopped is a list of row dicts, not a count",
              parsed['stages'][0]['stopped'],
              [{'id': 'b', 'reason': 'clean:role_account', 'detail': 'info@acme.com'}])

        # an unbalanced ledger still writes a file, with balanced: false.
        bad = Ledger('demo', vocabulary=REASONS, flag_vocabulary=FLAGS)
        bad.stage('clean').arrive(['x', 'y'])
        bad.stage('clean').pass_on('x')  # y left hanging
        bad_path, bad_report = write_report(
            tool='demo', label='unbalanced run', ledger=bad,
            started='2026-09-14T11:00:00Z', ended='2026-09-14T11:00:01Z',
            directory=d,
        )
        check("unbalanced run still writes a file", bad_path is not None, True)
        check("unbalanced report says so", bad_report['balanced'], False)
        check("unbalanced report lists why", len(bad_report['unbalanced']) > 0, True)
        with open(bad_path) as f:
            bad_parsed = json.load(f)
        check("unbalanced file on disk says so too", bad_parsed['balanced'], False)

        # a second write of the same label on the same day lands on -2.
        second = Ledger('demo', vocabulary=REASONS, flag_vocabulary=FLAGS)
        second.stage('clean').arrive('a')
        second.stage('clean').pass_on('a')
        second_path, second_report = write_report(
            tool='demo', label='Smoke Test!! Run', ledger=second,
            started='2026-09-14T12:00:00Z', ended='2026-09-14T12:00:01Z',
            directory=d,
        )
        check("collision lands on -2",
              os.path.basename(second_path), '2026-09-14-smoke-test-run-2.json')
        check("collision run_id matches the filename",
              second_report['run_id'], '2026-09-14-smoke-test-run-2')

        # OSError path: a directory that can't be created/written never raises.
        unwritable = os.path.join(d, 'nested', 'not-a-dir')
        # make a file where write_report would need a directory, forcing an OSError
        os.makedirs(os.path.join(d, 'nested'))
        with open(os.path.join(d, 'nested', 'not-a-dir'), 'w') as f:
            f.write('blocking file')
        blocked = Ledger('demo', vocabulary=REASONS, flag_vocabulary=FLAGS)
        blocked.stage('clean').arrive('a')
        blocked.stage('clean').pass_on('a')
        none_path, err_report = write_report(
            tool='demo', label='blocked', ledger=blocked,
            started='2026-09-14T13:00:00Z', ended='2026-09-14T13:00:01Z',
            directory=os.path.join(unwritable, 'runs'),
        )
        check("OSError returns None path, never raises", none_path, None)
        check("OSError report carries the error", 'run_report_error' in err_report, True)


TESTS = (test_ledger_law, test_vocabulary_shape, test_report_file)


def main() -> int:
    for fn in TESTS:
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all ledger tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
