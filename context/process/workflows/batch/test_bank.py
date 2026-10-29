"""Offline tests for bank.py's empty-find-list guard (DS9b fix): a find
list with no lines, and a list whose finder reports yield no people rows,
must both print one clear line and exit 0 WITHOUT writing the combined
CSVs or launching tools.ingest.run. A list with people must still write
the CSVs and run byte-for-byte as before. Nothing real is read or
written; everything lives under a temp cwd. stdlib only, no network.

    PYTHONPATH=. python3 context/process/workflows/batch/test_bank.py
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import date as _date

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('bank', os.path.join(HERE, 'bank.py'))
bk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bk)


class _FixedDate(_date):
    """bank.py names its combined CSVs with date.today(); pin it to the
    fixture date (2026-10-29, matched by write_find_list/write_report below)
    so this test stays deterministic on every day it runs, not just today."""

    @classmethod
    def today(cls):
        return _date(2026, 10, 29)


bk.date = _FixedDate

FAILURES: list[str] = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


class Root:
    """A temp dir as cwd, with the dirs bank.py's relative paths need."""

    def __enter__(self):
        self.old, self.dir = os.getcwd(), tempfile.mkdtemp(prefix='bank-test-')
        os.makedirs(os.path.join(self.dir, 'tools/finder/runs'))
        os.chdir(self.dir)
        return self.dir

    def __exit__(self, *exc):
        os.chdir(self.old)
        shutil.rmtree(self.dir, ignore_errors=True)


def write_find_list(lines: list[str]) -> str:
    path = 'tools/planner/runs/2026-10-29-b1-find.txt'
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as fh:
        for line in lines:
            fh.write(line + '\n')
    return path


def write_report(batch: str, domain: str, *, people_rows: list[dict] | None,
                  people_header: list[str] | None = 'full_name,email') -> None:
    """Writes a finder report json plus (optionally) a people/accounts csv
    beside it, in the naming bank.py's glob expects."""
    stem = f'tools/finder/runs/2026-10-29-{batch}-find-{bk.slug(domain)}'
    accounts_csv = f'{stem}-accounts.csv'
    with open(accounts_csv, 'w', newline='') as fh:
        fh.write('domain,name\n')
        fh.write(f'{domain},co\n')
    report: dict = {'cost': {'total_usd': 0.1}, 'report': {'accounts_csv': accounts_csv}}
    if people_rows is not None:
        people_csv = f'{stem}-people.csv'
        with open(people_csv, 'w', newline='') as fh:
            if people_header:
                fh.write(people_header + '\n')
            for row in people_rows:
                fh.write(','.join(row.values()) + '\n')
        report['report']['people_csv'] = people_csv
    with open(f'{stem}.json', 'w') as fh:
        json.dump(report, fh)


def run_bank(listfile: str) -> tuple[int, str]:
    buf = io.StringIO()
    old_argv = sys.argv
    sys.argv = ['bank.py', listfile]
    try:
        with redirect_stdout(buf):
            rc = bk.main()
    finally:
        sys.argv = old_argv
    return rc, buf.getvalue()


class FakeCompletedProcess:
    def __init__(self):
        self.returncode = 0


def _no_subprocess(cmd, **kw):
    raise AssertionError(f'bank.py must not launch a subprocess in the empty-bank case, got: {cmd}')


def test_empty_find_list():
    old_run = bk.subprocess.run
    bk.subprocess.run = _no_subprocess
    try:
        with Root():
            listfile = write_find_list([])
            rc, out = run_bank(listfile)
            check('empty find list: exit 0', rc, 0)
            check('empty find list: nothing-banked line', 'nothing banked' in out, True)
            check('empty find list: no people csv', any(f.endswith('-people.csv')
                  for f in os.listdir('tools/finder/runs')), False)
            check('empty find list: no accounts csv (combined)', any(f.startswith('2026-10-29-b1-accounts')
                  for f in os.listdir('tools/finder/runs')), False)
    finally:
        bk.subprocess.run = old_run


def test_reports_with_no_people():
    old_run = bk.subprocess.run
    bk.subprocess.run = _no_subprocess
    try:
        with Root():
            write_report('b1', 'co1.com', people_rows=None)   # finder report exists, no people_csv at all
            listfile = write_find_list(['b1 co1.com'])
            rc, out = run_bank(listfile)
            check('no-people reports: exit 0', rc, 0)
            check('no-people reports: nothing-banked line', 'nothing banked' in out, True)
            check('no-people reports: not the re-pick wording', 'every account re-picked' in out, False)
            check('no-people reports: no combined people csv', os.path.exists(
                'tools/finder/runs/2026-10-29-b1-people.csv'), False)
    finally:
        bk.subprocess.run = old_run


def test_reports_all_missing_is_a_failure():
    """A non-empty find list (accounts that WERE searched) whose finder
    reports are all missing is a finder failure, not a re-pick — it must
    keep the old crash's loud signal (non-zero exit, the missing list
    printed) instead of reading as the quiet, expected re-pick case."""
    old_run = bk.subprocess.run
    bk.subprocess.run = _no_subprocess
    try:
        with Root():
            listfile = write_find_list(['b1 co1.com', 'b1 co2.com'])   # no reports written for either
            rc, out = run_bank(listfile)
            check('all reports missing: exit code is 1 (non-zero)', rc, 1)
            check('all reports missing: not the re-pick wording', 'every account re-picked' in out, False)
            check('all reports missing: missing domains named', 'co1.com' in out and 'co2.com' in out, True)
    finally:
        bk.subprocess.run = old_run


def test_reports_with_people_still_bank():
    # the real tail end shells out to `tools.ingest.run`, which needs a live
    # CRM and network; stub subprocess.run so this stays offline, and check
    # only that bank.py itself got past the guard, wrote the CSVs, and still
    # tried to launch the ingest run (same `cmd` shape as before the fix).
    calls = []
    old_run = bk.subprocess.run
    bk.subprocess.run = lambda cmd, **kw: (calls.append(cmd), FakeCompletedProcess())[1]
    try:
        with Root():
            write_report('b1', 'co1.com', people_rows=[{'full_name': 'Jo Smith', 'email': 'jo@co1.com'}])
            listfile = write_find_list(['b1 co1.com'])
            rc, out = run_bank(listfile)
            check('people present: no early-exit line', 'nothing banked' in out, False)
            people_csv = 'tools/finder/runs/2026-10-29-b1-people.csv'
            check('people present: people csv written', os.path.exists(people_csv), True)
            with open(people_csv) as fh:
                rows = fh.read().splitlines()
            check('people present: header written', rows[0], 'full_name,email')
            check('people present: row written', rows[1], 'Jo Smith,jo@co1.com')
            check('people present: accounts csv written', os.path.exists(
                'tools/finder/runs/2026-10-29-b1-accounts.csv'), True)
            check('people present: ingest run still launched', len(calls), 1)
            check('people present: rc propagated', rc, 0)
    finally:
        bk.subprocess.run = old_run


def main() -> int:
    test_empty_find_list()
    test_reports_with_no_people()
    test_reports_all_missing_is_a_failure()
    test_reports_with_people_still_bank()
    print(f'{len(FAILURES)} FAILED' if FAILURES else 'all bank tests passed')
    return 1 if FAILURES else 0


if __name__ == '__main__':
    sys.exit(main())
