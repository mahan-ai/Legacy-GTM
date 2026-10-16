"""Offline test: the Cursor round stops on find.sh's spend-guard refuse
(contract C1, speed-up 2026-10-16) instead of running the finder directly on
every account it left without a report. Reuses test_round.py's fake repo
(fake batch.py, pick.py, find.sh, finder, bank.py at their real paths), with
find.sh swapped for one that refuses the way the real one does. Nothing is
paid, nothing touches git, Attio or the network.

    python3 context/process/workflows/batch-cursor/test_find_guard.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location('test_round_harness', os.path.join(HERE, 'test_round.py'))
tr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tr)

FAILURES: list[str] = []
REFUSE = ("spend guard: REFUSE Apify has $7.00 left of this cycle's cap (under $10, resets 2026-11-01): "
          "raise the cap at console.apify.com or wait for the reset")


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}\n     got  {got!r}\n     want {want!r}')


def fake_find_sh(root: str, lines: list[str], code: int) -> None:
    """find.sh replaced by one that prints `lines`, searches nothing, exits `code`."""
    body = '#!/bin/bash\n' + ''.join(f"printf '%s\\n' {shlex.quote(x)}\n" for x in lines) + f'exit {code}\n'
    with open(os.path.join(root, 'context/process/workflows/batch/find.sh'), 'w') as f:
        f.write(body)


def prepare(root: str) -> dict:
    with open(os.path.join(root, tr.RUNS, f'{tr.D}-{tr.L}-round-prepare.json')) as f:
        return json.load(f)


def test_refuse_stops_before_any_direct_retry():
    with tr.repo({}) as (root, rp):
        fake_find_sh(root, [REFUSE, 'finder: not started, the spend guard refused (SPEND_GUARD=0 skips it)'], 1)
        tr.init(rp, 'b1,b2')
        code, out = tr.call(rp, 'next', '--max-seconds', '8', '--settle', '0.2')
        check('the refuse fails prepare', (code, out.strip().splitlines()[-1]), (1, 'NEXT: stop and report this error'))
        check('the reason is printed', 'the spend guard refused' in out and '$7.00 left' in out, True)
        check('no direct finder retry ran', [x for x in tr.calls(root) if x.startswith('finder')], [])
        check('bank never ran', [x for x in tr.calls(root) if x.startswith('bank')], [])
        check('prepare recorded as failed', prepare(root).get('status'), 'failed')


def test_warn_or_other_exit_keeps_todays_retry():
    # a warn line and exit 0: the guard never blocks; the missing reports are retried as before
    with tr.repo({}) as (root, rp):
        fake_find_sh(root, ['spend guard: warn Findymail has no capacity (balance 0): the waterfall skips it'], 0)
        tr.init(rp, 'b1')
        code, out = tr.call(rp, 'next', '--max-seconds', '8', '--settle', '0.2')
        pf = prepare(root)
        check('prepare done', pf['status'], 'done')
        check('every account retried directly', len(pf['steps']['find']['retried']), 3)
    # exit 1 with no REFUSE line (find.sh broke some other way): retried, not stopped
    with tr.repo({}) as (root, rp):
        fake_find_sh(root, ['xargs: something went wrong'], 1)
        tr.init(rp, 'b1')
        code, out = tr.call(rp, 'next', '--max-seconds', '8', '--settle', '0.2')
        pf = prepare(root)
        check('a non-guard exit 1 still retries', (pf['status'], len(pf['steps']['find']['retried'])), ('done', 3))


TESTS = (test_refuse_stops_before_any_direct_retry, test_warn_or_other_exit_keeps_todays_retry)


def main() -> int:
    saved = {k: os.environ.get(k) for k in ('ROUND_ROOT', 'ROUND_BATCH_PY', 'GIT_LOCK_PATH', 'PLAN_LOCK_PATH',
                                            'ROUND_POINTER')}
    try:
        for t in TESTS:
            n = len(FAILURES)
            try:
                t()
            except Exception as e:  # noqa: BLE001
                import traceback
                FAILURES.append(f'{t.__name__} raised {type(e).__name__}: {e}\n{traceback.format_exc()}')
            print(f"{'ok  ' if len(FAILURES) == n else 'FAIL'} {t.__name__}")
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print(f'all {len(TESTS)} find guard tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
