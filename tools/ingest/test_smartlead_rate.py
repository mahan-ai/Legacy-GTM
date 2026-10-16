"""`SmartleadProvider`'s two run-report facts (contract C2, speed-up
2026-10-16): `throttled`, the 429s it retried and then got through, and
`ratelimit_min_remaining`, the lowest `x-ratelimit-remaining` any response
carried. Fake `urlopen` only: nothing reaches Smartlead.

    python3 -m tools.ingest.test_smartlead_rate
"""
from __future__ import annotations

import io
import sys
import urllib.error
import urllib.request

from .smartlead import SmartleadError, SmartleadProvider

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


class _Response:
    def __init__(self, body: bytes = b'{"ok": true}', headers=None):
        self._body, self.headers = body, headers or {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _http_error(req, code, headers=None):
    return urllib.error.HTTPError(getattr(req, "full_url", "https://x"), code, "err", headers or {},
                                  io.BytesIO(b""))


def _scripted(steps):
    """A fake urlopen playing `steps` in order: an int is an HTTP error code,
    a dict is a 200 with those headers. Returns (fake, calls)."""
    calls = {"n": 0}

    def fake(req, timeout=None):
        step = steps[min(calls["n"], len(steps) - 1)]
        calls["n"] += 1
        if isinstance(step, tuple):
            raise _http_error(req, step[0], step[1])
        if isinstance(step, int):
            raise _http_error(req, step)
        return _Response(headers=step)
    return fake, calls


def _call(p, fake, method="GET", path="/campaigns", body=None):
    real = urllib.request.urlopen
    urllib.request.urlopen = fake
    try:
        return p._request(method, path, body)
    finally:
        urllib.request.urlopen = real


def _provider(**kw):
    return SmartleadProvider(api_key="test-key", dry_run=False, sleep=lambda s: None, **kw)


def test_fresh_provider_has_nothing_to_report():
    p = _provider()
    check("fresh: throttled 0", p.throttled, 0)
    check("fresh: no headroom read yet", p.ratelimit_min_remaining, None)


def test_recovered_429s_are_counted():
    p = _provider()
    fake, calls = _scripted([429, 429, {}])
    check("two 429s then a 200: the call gets through", _call(p, fake), {"ok": True})
    check("two 429s then a 200: both counted", p.throttled, 2)
    fake, _ = _scripted([429, {}])
    _call(p, fake, "POST", "/campaigns/1/leads", {"lead_list": []})
    check("a write's recovered 429 counts too (a 429 never landed)", p.throttled, 3)
    fake, _ = _scripted([{}])
    _call(p, fake)
    check("a clean call adds nothing", p.throttled, 3)


def test_unrecovered_429s_are_not_counted():
    p = _provider(max_retries=2)
    fake, calls = _scripted([429])
    try:
        _call(p, fake)
        check("429s past max_retries raise", "no raise", "SmartleadError")
    except SmartleadError:
        pass
    check("429s past max_retries: three attempts", calls["n"], 3)
    check("a call that still failed is not counted as recovered", p.throttled, 0)


def test_5xx_retries_are_not_throttling():
    p = _provider()
    fake, _ = _scripted([503, 502, {}])
    _call(p, fake)
    check("a GET's 5xx retries are not 429s", p.throttled, 0)


def test_lowest_ratelimit_remaining():
    p = _provider()
    for headers in ({"x-ratelimit-limit": "200", "x-ratelimit-remaining": "150"},
                    {"X-RateLimit-Remaining": "90"},                 # any header case
                    {"x-ratelimit-remaining": "120"},
                    {"x-ratelimit-remaining": "lots"},               # unreadable: ignored
                    {"content-type": "application/json"}):           # none at all
        fake, _ = _scripted([headers])
        _call(p, fake)
    check("the lowest remaining seen", p.ratelimit_min_remaining, 90)
    fake, _ = _scripted([(429, {"x-ratelimit-remaining": "0", "Retry-After": "1"}), {"x-ratelimit-remaining": "199"}])
    _call(p, fake)
    check("a 429's own header counts (that is the wall)", (p.ratelimit_min_remaining, p.throttled), (0, 1))


TESTS = (test_fresh_provider_has_nothing_to_report, test_recovered_429s_are_counted,
         test_unrecovered_429s_are_not_counted, test_5xx_retries_are_not_throttling,
         test_lowest_ratelimit_remaining)


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} smartlead rate tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
