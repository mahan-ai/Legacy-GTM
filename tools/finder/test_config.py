"""
Tests for `config.py` (bug 37, 2026-10-09): the built-in defaults are the
numbers in `config.json`, and a broken `config.json` fails loudly instead
of silently running on those defaults. Stdlib only, zero network.

    python3 -m tools.finder.test_config
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

from . import config

FAILURES: list[str] = []


def check(name: str, got, want) -> None:
    if got != want:
        FAILURES.append(f'{name}: got {got!r}, want {want!r}')


def test_default_matches_file() -> None:
    """Every key of `config.json` holds the same value in `DEFAULT`, and
    `DEFAULT` names nothing the file does not (drift on 2026-10-09:
    Anymailfinder 0.0725 vs 0.02, 7 team-page paths vs 13)."""
    with open(os.path.join(os.path.dirname(config.__file__), 'config.json')) as f:
        on_disk = json.load(f)
    check('same keys', sorted(config.DEFAULT), sorted(on_disk))
    for key in on_disk:
        check(f'DEFAULT[{key!r}] is the file', config.DEFAULT.get(key), on_disk[key])
    costs = config.DEFAULT['unit_cost_usd']
    check('the three paid finders', (costs['anymailfinder_find'], costs['icypeas_find'],
                                     costs['enrow_find']), (0.02, 0.019, 0.017))
    check('13 team-page paths', len(config.DEFAULT['team_pages']['paths']), 13)
    check('finder order (icypeas, enrow dropped 2026-10-16)', config.DEFAULT['finder_order'],
          ['findymail', 'prospeo', 'anymailfinder'])
    pulls = config.DEFAULT['persona_pulls']
    check('the one merged search is active (Luka, 2026-10-14)', pulls['active'], ['M'])
    check("M: 48 titles, a 200 cap, no seniority or exclusion filter",
          (len(pulls['pulls']['M']['jobTitles']), pulls['pulls']['M']['maxItems'],
           pulls['pulls']['M']['maxItemsPerCompany'], sorted(pulls['pulls']['M'])),
          (48, 200, 200, ['jobTitles', 'maxItems', 'maxItemsPerCompany']))
    check('the five pulls stay defined for the rollback',
          [k for k in ('E', 'L', 'A', 'O', 'X') if k in pulls['pulls']
           and k in pulls['expected_profiles']], ['E', 'L', 'A', 'O', 'X'])
    check('M priced at 22 profiles', pulls['expected_profiles']['M'], 22)
    check('pull cache kept 3 days; batching stays off',
          (pulls['cache_ttl_days'], pulls['batch']['enabled']), (3, False))


def test_broken_file_raises() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        missing = os.path.join(tmp, 'none.json')
        check('a missing file falls back to DEFAULT', config.load(missing), config.DEFAULT)
        for body, words in (('{"usd_per_run": 30,', 'not valid JSON'),
                            ('[1, 2]', 'not a JSON object')):
            path = os.path.join(tmp, 'config.json')
            with open(path, 'w') as f:
                f.write(body)
            try:
                config.load(path)
                FAILURES.append(f'{body!r}: load() returned instead of raising')
            except ValueError as e:
                check(f'{body!r}: the error names the file and the problem',
                      (path in str(e), words in str(e)), (True, True))
        with open(path, 'w') as f:
            f.write('{"unit_cost_usd": {"verify": 0.003}}')
        merged = config.load(path)
        check('a partial file still merges onto DEFAULT',
              (merged['unit_cost_usd']['verify'], merged['unit_cost_usd']['enrow_find'],
               merged['roster_cap']), (0.003, 0.017, 50))
        with open(path, 'w') as f:
            f.write('{"persona_pulls": {"active": ["E", "L", "A", "O", "X"]}}')
        rolled = config.load(path)['persona_pulls']
        check('the rollback is one line: active back to the five, the pulls kept',
              (rolled['active'], sorted(rolled['pulls']), rolled['actor']),
              (['E', 'L', 'A', 'O', 'X'], ['A', 'E', 'L', 'M', 'O', 'X'],
               'harvestapi~linkedin-company-employees'))


TESTS = (test_default_matches_file, test_broken_file_raises)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 — a crash is a failure, keep going
            FAILURES.append(f'{fn.__name__} raised {type(e).__name__}: {e}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILED\n')
        for f in FAILURES:
            print(f'  - {f}\n')
        return 1
    print(f'all {len(TESTS)} config tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
