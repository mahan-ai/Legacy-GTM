"""
Tests for Apify's throttle count (contract C2, 2026-10-16): the client keeps
its 1/2/4/8/15 s retries, a run start Apify refused for capacity (402
`actor-memory-limit-exceeded` / `concurrent-runs-limit-exceeded`) is retried
like a 429, and every 429 / refusal a call recovered from adds up in
`ApifyClient.throttled`, reported as `{"apify": n}` (absent = 0). Real
`_request`, a fake `urlopen`, no sleeping, no network:

    python3 -m tools.finder.test_apify_throttle
"""
from __future__ import annotations

import io
import json
import sys
import threading
import urllib.error
import urllib.request


def _no_network(*args, **kwargs):
    raise AssertionError('network call in test')


urllib.request.urlopen = _no_network  # every test below must stay off the network

from . import apify as apify_mod  # noqa: E402
from .apify import ApifyClient, ApifyError  # noqa: E402

FAILURES: list[str] = []
SLEEPS: list[float] = []
apify_mod.time.sleep = SLEEPS.append  # the backoff is recorded, never slept


def check(label: str, got, want) -> None:
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + ('' if ok else f'\n        got  {got!r}\n        want {want!r}'))
    if not ok:
        FAILURES.append(label)


def http_error(code: int, error_type: str | None = None) -> urllib.error.HTTPError:
    body = json.dumps({'error': {'type': error_type, 'message': 'x'}}).encode() if error_type else b'oops'
    return urllib.error.HTTPError('https://api.apify.com/v2/x', code, 'err', {}, io.BytesIO(body))


class Script:
    """`urlopen` answering from a per-path script: an int or (int, type) is
    an HTTPError, anything else the JSON body of a 200. The last answer
    repeats. Thread-safe; counts calls."""

    def __init__(self, answers: dict[str, list]) -> None:
        self.answers = {k: list(v) for k, v in answers.items()}
        self.calls = 0
        self.lock = threading.Lock()

    def __call__(self, req, timeout=None):
        path = req.full_url.split('/v2', 1)[1]
        with self.lock:
            self.calls += 1
            queue = self.answers[path]
            answer = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(answer, int):
            raise http_error(answer)
        if isinstance(answer, tuple):
            raise http_error(*answer)
        return io.BytesIO(json.dumps(answer).encode())


def client_with(script: Script) -> ApifyClient:
    apify_mod.urllib.request.urlopen = script
    SLEEPS.clear()
    return ApifyClient('test-token', poll_s=0, settle_poll_s=0)


def test_recovered_429s_are_counted() -> None:
    c = client_with(Script({'/x': [429, 429, {'data': 1}]}))
    check('two 429s then an answer: the answer', c._request('GET', '/x'), {'data': 1})
    check('the backoff is unchanged: 1 s, 2 s', SLEEPS, [1, 2])
    check('both 429s counted', (c.throttled, c.throttle_report()), (2, {'apify': 2}))


def test_nothing_throttled_reports_nothing() -> None:
    c = client_with(Script({'/x': [{'ok': True}]}))
    c._request('GET', '/x')
    check('no 429: throttled 0, report empty (absent = 0)', (c.throttled, c.throttle_report()), (0, {}))
    c = client_with(Script({'/x': [500, 503, {'ok': True}]}))
    c._request('GET', '/x')
    check('5xx retries are not throttling', (c.throttled, SLEEPS), (0, [1, 2]))


def test_capacity_refusal_is_retried_and_counted() -> None:
    for kind in ('actor-memory-limit-exceeded', 'concurrent-runs-limit-exceeded'):
        c = client_with(Script({'/acts/a~b/runs': [(402, kind), {'data': {'id': 'r1'}}]}))
        check(f'402 {kind}: retried, then started',
              (c._request('POST', '/acts/a~b/runs', {}), SLEEPS, c.throttled), ({'data': {'id': 'r1'}}, [1], 1))


def test_other_402_raises_at_once() -> None:
    script = Script({'/acts/a~b/runs': [(402, 'not-enough-usage-to-run-paid-actor')]})
    c = client_with(script)
    try:
        c._request('POST', '/acts/a~b/runs', {})
        got = 'no raise'
    except ApifyError as e:
        got = '402' in str(e)
    check('a 402 that is not a capacity refusal: raises at once, no retry, not counted',
          (got, script.calls, SLEEPS, c.throttled), (True, 1, [], 0))


def test_unrecovered_429s_raise_and_do_not_count() -> None:
    script = Script({'/x': [429]})
    c = client_with(script)
    try:
        c._request('GET', '/x')
        got = 'no raise'
    except ApifyError as e:
        got = 'failed after 5 attempts' in str(e)
    check('five 429s: ApifyError after the 1/2/4/8/15 s backoff',
          (got, script.calls, SLEEPS), (True, 5, [1, 2, 4, 8, 15]))
    check('a call that never recovered is not counted (the run shows ERROR instead)', c.throttled, 0)


def test_count_holds_across_threads() -> None:
    n = 16
    c = client_with(Script({f'/x/{i}': [429, {'i': i}] for i in range(n)}))
    threads = [threading.Thread(target=c._request, args=('GET', f'/x/{i}')) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check('16 threads, one recovered 429 each: 16 counted', c.throttle_report(), {'apify': n})


def test_run_actor_counts_a_throttled_start() -> None:
    c = client_with(Script({
        '/acts/a~b/runs?maxTotalChargeUsd=5.0000': [429, {'data': {'id': 'r1', 'defaultDatasetId': 'd1',
                                                                   'status': 'SUCCEEDED', 'usageTotalUsd': 0.03}}],
        '/actor-runs/r1': [{'data': {'id': 'r1', 'defaultDatasetId': 'd1', 'status': 'SUCCEEDED',
                                     'usageTotalUsd': 0.03}}],
        '/datasets/d1/items?clean=true&format=json': [[{'name': 'A'}]],
    }))
    run = c.run_actor('a/b', {})
    check('a start throttled once still succeeds with its items',
          (run.status, len(run.items), c.throttle_report()), ('SUCCEEDED', 1, {'apify': 1}))


def main() -> int:
    for name, fn in list(globals().items()):
        if name.startswith('test_') and callable(fn):
            print(name)
            fn()
    if FAILURES:
        print(f'\n{len(FAILURES)} FAILED')
        for f in FAILURES:
            print(f'  - {f}')
        return 1
    print('\nall Apify throttle tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
