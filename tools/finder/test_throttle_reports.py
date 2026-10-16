"""Contract C2 across the finder's run reports (speed-up 2026-10-16,
integration): `throttled: {"<vendor>": n}` carries the http.py vendors AND
the Apify client's own count, in the find report and the contact report,
and Prospeo's one wait for its minute is counted when it got past the 429.
Offline: fixture clients and fake transports only.

    python3 -m tools.finder.test_throttle_reports
"""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile

from . import http as http_mod
from .finders import Findymail, Prospeo
from .http import Response, throttled, throttled_since

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


class ThrottledApify:
    """Any fixture Apify client, plus the real client's `throttle_report`."""

    def __init__(self, inner, n: int) -> None:
        self._inner, self._n = inner, n

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def throttle_report(self) -> dict:
        return {'apify': self._n} if self._n else {}


def test_prospeo_wait_is_counted() -> None:
    from .test_finders_parallel import people

    def run(answers):
        sent: list[int] = []

        def transport(url, headers, body):
            sent.append(1)
            return answers[min(len(sent), len(answers)) - 1]
        v = Prospeo('k', transport=transport)
        v.sleep = lambda s: None
        before = throttled()
        results = v.find(people(2), lambda f: None)
        return throttled_since(before), [r.verdict for r in results]

    ok = Response(200, {'error': False, 'matched': [], 'not_matched': [p.ledger_id for p in people(2)]}, '')
    # what urllib_transport hands back after its 4 retries all met a 429
    gave_up = Response(429, {'error': True, 'error_code': 'RATE_LIMITED'}, '', throttled=4)
    check('prospeo: the minute wait got past it: 4 retried + the one the wait answered',
          run([gave_up, ok]), ({'prospeo': 5}, ['not_found', 'not_found']))
    check('prospeo: still throttled after the wait: nothing counted (a final 429)',
          run([gave_up, gave_up])[0], {})
    check('prospeo: answered first time: nothing counted', run([ok])[0], {})
    fm = Findymail('k', transport=lambda u, h, b: Response(429, {'message': 'Too Many Attempts.'}, '', throttled=4))
    fm.sleep = lambda s: None
    before = throttled()
    fm.find(people(1), lambda f: None)
    check('findymail: no minute wait, so a final 429 counts nothing', throttled_since(before), {})


def test_contact_report_merges_apify() -> None:
    from . import test_contact as tc
    from .contact import run_contact

    with tempfile.TemporaryDirectory() as d:
        fakes, sent = tc._fakes(dry_run=True)
        fakes['apify'] = ThrottledApify(fakes['apify'], 3)
        inner = fakes['transport']
        fakes['transport'] = lambda url, headers, body: http_mod._answer(url, 1, inner(url, headers, body))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            _, report = run_contact(picks=tc.FIXTURE_PICKS['picks'], apply=False, label='t',
                                    today=tc.TODAY, runs_directory=d, **fakes)
        calls: dict[str, int] = {}
        for url, _ in sent:
            calls[http_mod.vendor_of(url)] = calls.get(http_mod.vendor_of(url), 0) + 1
        check('contact report: http.py vendors and Apify in one block',
              report['report']['throttled'], {**calls, 'apify': 3})


def test_find_report_has_throttled() -> None:
    from . import test_find as tf

    with tempfile.TemporaryDirectory() as tmp, tf._bank_caps(99, 99):
        code, report, _ = tf._batch(tmp, label='quiet', clients=tf._fixture_clients())
        check('find report: exit 0', code, 0)
        check('find report: throttled is {} when nothing was throttled',
              report['report'].get('throttled'), {})
    with tempfile.TemporaryDirectory() as tmp, tf._bank_caps(99, 99):
        clients = tf._fixture_clients()
        clients['apify'] = ThrottledApify(clients['apify'], 2)
        fetch, seen = clients['fetch'], []

        def throttled_fetch(*args, **kwargs):
            if not seen:        # one page fetch that was throttled once, then answered
                seen.append(1)
                http_mod.count_throttled('exa', 1)
            return fetch(*args, **kwargs)
        clients['fetch'] = throttled_fetch
        code, report, _ = tf._batch(tmp, label='busy', clients=clients)
        check('find report: exit 0 (throttled run)', code, 0)
        check('find report: the http.py count and Apify\'s in one block',
              report['report'].get('throttled'), {'exa': 1, 'apify': 2})


TESTS = (test_prospeo_wait_is_counted, test_contact_report_merges_apify, test_find_report_has_throttled)


def main() -> int:
    for t in TESTS:
        n = len(FAILURES)
        try:
            t()
        except Exception as e:  # noqa: BLE001
            import traceback
            FAILURES.append(f'{t.__name__} raised {type(e).__name__}: {e}\n{traceback.format_exc()}')
        print(f"{'ok  ' if len(FAILURES) == n else 'FAIL'} {t.__name__}")
    if FAILURES:
        print(f'{len(FAILURES)} FAILED')
        for f in FAILURES:
            print('  -', f)
        return 1
    print(f'all {len(TESTS)} throttle report tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
