"""
Exa search client. The only place in tools/research that talks to Exa.

One endpoint, one shape: POST https://api.exa.ai/search with `numResults`
and `contents.text.maxCharacters` to cap what comes back per hit before it
ever reaches a pack (tools/research/discover.py trims further on top of
that). Retry/rate-limit shape is copied from tools/ingest/attio.py's
`_Limiter` and `_request` — same minimum-interval throttle, same "429 and
5xx are worth retrying, everything else isn't" rule.

A 402, or any body naming the vendor's own NO_MORE_CREDITS tag or "credits
limit" phrasing, is not one of those retryable statuses — it is Exa
declining to bill the call at all, on every future call until the workspace
is topped up. That raises `ExaCreditsExhausted`, a distinct `ExaError`
subclass carrying the vendor's body text verbatim, immediately and without
retrying. A caller stopping a row on it cites that message, never a generic
api_error (context/process/e2e-tests.md: "credits exhausted is not 'not
found'").

`offline=True` is the only thing tools/research's tests use to avoid the
network: it returns `[]` and counts a skipped search, nothing more. Never
monkeypatch `urllib` to fake a response — a caller that wants a canned
answer should pass its own object exposing `.search()` instead of this
class.

The key is read once, from `EXA_API_KEY` in the environment, and never
printed or logged — not even in an error message.

Safe to share between threads (2026-10-16, discover.py searches 4 people at
once): the counters and the `max_searches` check sit under one lock, every
attempt (retries too) waits its turn at the `QPS` limiter, and `last_cost` /
`last_cost_exact` are per thread, so a caller reads its own call's cost.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request

URL = 'https://api.exa.ai/search'
_RETRIES = 5
# Searches per second per process. Exa allows 10/s per key
# (exa.ai/docs/reference/rate-limits); a Cursor round runs 4 batch processes at
# once, so 2/s each keeps the key at 8/s (4/s until 2026-10-16: 16/s).
QPS = 2.0


class ExaError(RuntimeError):
    """Raised on a non-2xx response, an unparseable body, or a budget
    refusal. Never carries the API key."""


class ExaCreditsExhausted(ExaError):
    """Raised when Exa refuses a call because the workspace is out of
    credits: HTTP 402, or a body mentioning NO_MORE_CREDITS or "credits
    limit" on any status. A distinct type from ExaError on purpose — this
    is the vendor refusing to bill the call, not the API malfunctioning,
    so a caller must never fold it into a generic api_error stop. Carries
    the vendor's response body text verbatim as its message."""


def _is_credits_refusal(code: int, body: str) -> bool:
    """Pure, so the classification is testable without urllib or the
    network (this module's rule: never monkeypatch urllib to fake a
    response)."""
    return code == 402 or 'NO_MORE_CREDITS' in body or 'credits limit' in body


class _Limiter:
    """Minimum-interval throttle. Cheap, and enough for a batch job."""

    def __init__(self, qps: float) -> None:
        self._interval = 1.0 / qps
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            if now < self._next:
                time.sleep(self._next - now)
                now = time.monotonic()
            self._next = now + self._interval


class Exa:
    # discover.py searches several people at once only with a client that
    # says it can take it (a test fake that answers in call order cannot).
    threadsafe = True

    def __init__(self, api_key: str | None = None, *, offline: bool = False,
                 num_results: int = 3, max_searches: int = 200,
                 max_chars: int = 900, qps: float = QPS, timeout: int = 30) -> None:
        self._key = api_key or os.environ.get('EXA_API_KEY')
        self._lock = threading.Lock()      # the counters and the max_searches check
        self._in_flight = 0                # searches past the budget check, not counted yet
        self._local = threading.local()    # last_cost / last_cost_exact, per thread
        self.offline = offline
        # `num_results` does double duty, honestly: Exa returns contents
        # text for every result it hands back, so "how many results come
        # back" and "how many of them get contents" are the same knob on
        # this one-call client -- there is no vendor feature to fetch more
        # candidate URLs than that and only get text for the top few. The
        # CLI's `--contents-top-n` sets this value; default 3 (was 5 until
        # 2026-09-15's Exa spend cut, decisions.md 21:13) matches what this
        # client already did before it was configurable.
        self.num_results = num_results
        self.max_searches = max_searches
        self.max_chars = max_chars
        self.timeout = timeout
        self._limiter = _Limiter(qps)
        self.searches = 0
        self.searches_skipped = 0
        self.errors = 0
        # Set after every completed (non-offline) call. `last_cost` is
        # Exa's own `costDollars.total` for that one call when the response
        # carried it, else None -- callers (discover.py) fall back to the
        # flat per-search estimate only when this is None, so real spend
        # is used the moment the vendor reports it instead of forever
        # guessing. `last_cost_exact` says which case just happened.
        self.last_cost = None
        self.last_cost_exact = False

    @property
    def last_cost(self) -> float | None:
        return getattr(self._local, 'cost', None)

    @last_cost.setter
    def last_cost(self, v: float | None) -> None:
        self._local.cost = v

    @property
    def last_cost_exact(self) -> bool:
        return getattr(self._local, 'exact', False)

    @last_cost_exact.setter
    def last_cost_exact(self, v: bool) -> None:
        self._local.exact = v

    def _bump(self, name: str) -> None:
        with self._lock:
            setattr(self, name, getattr(self, name) + 1)

    def search(self, query: str, *, num_results: int | None = None) -> list[dict]:
        if self.offline:
            self._bump('searches_skipped')
            self.last_cost = None
            self.last_cost_exact = False
            return []
        with self._lock:
            # A search in flight counts against the budget too: N threads
            # never overshoot max_searches by N-1.
            if self.searches + self._in_flight >= self.max_searches:
                raise ExaError(f'budget exhausted: max_searches={self.max_searches}')
            if not self._key:
                self.errors += 1
                raise ExaError('EXA_API_KEY is not set')
            self._in_flight += 1
        try:
            return self._search(query, num_results)
        finally:
            with self._lock:
                self._in_flight -= 1

    def _search(self, query: str, num_results: int | None) -> list[dict]:
        n = self.num_results if num_results is None else num_results
        body = json.dumps({
            'query': query,
            'numResults': n,
            'contents': {'text': {'maxCharacters': self.max_chars}},
        }).encode()

        last = ''
        raw_bytes = None
        for attempt in range(_RETRIES):
            self._limiter.wait()           # a retry is a call too: it waits its turn
            req = urllib.request.Request(
                URL, method='POST',
                headers={'x-api-key': self._key, 'Content-Type': 'application/json'},
                data=body,
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    raw_bytes = resp.read()
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors='replace')[:300]
                if _is_credits_refusal(e.code, detail):
                    self._bump('errors')
                    raise ExaCreditsExhausted(detail) from None
                if e.code == 429 or e.code >= 500:
                    last = f'{e.code}: {detail}'
                    time.sleep(min(2 ** attempt, 15))
                    continue
                self._bump('errors')
                raise ExaError(f'POST /search -> {e.code}: {detail}') from None
            except Exception as e:  # network blip
                last = str(e)
                time.sleep(min(2 ** attempt, 15))
        else:
            self._bump('errors')
            raise ExaError(f'POST /search failed after {_RETRIES} attempts: {last}')

        try:
            parsed = json.loads(raw_bytes)
        except (ValueError, TypeError) as e:
            self._bump('errors')
            raise ExaError(f'unparseable response: {e}') from None

        self._bump('searches')             # before the in-flight count drops: never under the budget
        self.last_cost, self.last_cost_exact = _extract_cost(parsed)
        return _normalize(parsed)


def _extract_cost(raw) -> tuple[float | None, bool]:
    """Pulls `costDollars.total` out of Exa's own response body. Returns
    `(None, False)` when the body doesn't carry it (an older API version,
    or a shape this client doesn't recognise) so a caller can fall back to
    an estimate instead of a fabricated exact number."""
    if isinstance(raw, dict):
        cd = raw.get('costDollars')
        if isinstance(cd, dict):
            total = cd.get('total')
            if isinstance(total, (int, float)) and not isinstance(total, bool):
                return float(total), True
    return None, False


def _normalize(raw) -> list[dict]:
    """Accepts `{"results": [...]}` or a bare list; anything else is an
    unparseable body. Each hit becomes `{title,url,publishedDate,author,
    text,score}` with '' defaults, so a caller never has to guard a missing
    key."""
    if isinstance(raw, dict):
        hits = raw.get('results')
        if hits is None:
            raise ExaError("unparseable response: no 'results' key")
    elif isinstance(raw, list):
        hits = raw
    else:
        raise ExaError(f'unparseable response shape: {type(raw).__name__}')

    out = []
    for h in hits:
        if not isinstance(h, dict):
            continue
        out.append({
            'title': h.get('title') or '',
            'url': h.get('url') or '',
            'publishedDate': h.get('publishedDate') or '',
            'author': h.get('author') or '',
            'text': h.get('text') or '',
            # Numeric, not '': build_pack ranks hits by -score, so a missing
            # score has to sort as "worst", not crash the comparison.
            'score': h.get('score') if isinstance(h.get('score'), (int, float)) else 0,
        })
    return out
