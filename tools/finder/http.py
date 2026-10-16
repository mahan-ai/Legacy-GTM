"""
tools/finder/http.py — the injectable network seam every finder adapter
calls through.

A `Transport` is just `(url, headers, json_body) -> Response`. Every
adapter in `finders.py` takes one as a constructor argument, defaulting to
`urllib_transport`, so tests hand it a fixture replayer instead and never
touch the network (context/process/e2e-tests.md: "tests never call a live
vendor").

NEVER put an API key in a URL or in a log line — keys ride only in
`headers`, which the caller builds from its own constructor argument, never
printed here.

Throttling is counted (2026-10-16, email lookups 8 at a time): every 429 a
call retried and then got past is added to a per-vendor tally
(`throttled()`, keyed by the host's name: app.findymail.com -> findymail),
which a run report hands on as `throttled: {"<vendor>": n}` via
`throttled_since` (absent = 0). A call that still ends on a 429 is not
counted here: it is a final 429, visible in the report's
`vendor_http_status`.
"""
from __future__ import annotations

import http.client
import json as _json
import random
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Callable
from urllib.parse import urlparse

# 429 and 5xx are worth a retry (a vendor's own rate limit or a blip); every
# other status is the vendor's actual answer and is returned as-is,
# including the 4xx bodies that carry the refusal message finders.py needs
# to read (a 402/423 body, not just its status, is what tells a "credits"
# refusal apart from any other 4xx).
_RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
# 4 retries at 0.5, 1, 2 and 4 s, each plus up to half again of jitter so
# parallel lookups don't retry in lockstep. A longer Retry-After (seconds or
# an HTTP date) is honoured, up to MAX_RETRY_AFTER_SECONDS.
_MAX_RETRIES = 4
_BASE_DELAY_SECONDS = 0.5
_MAX_DELAY_SECONDS = 8.0
MAX_RETRY_AFTER_SECONDS = 30.0
_sleep = time.sleep          # tests swap it: a retry test never waits

_THROTTLED: dict[str, int] = {}
_THROTTLED_LOCK = threading.Lock()


@dataclass
class Response:
    status: int
    body: dict | None
    text: str
    # lower-cased response headers ({} for a fixture or a transport failure)
    headers: dict = field(default_factory=dict)
    # the 429s this call retried before this answer
    throttled: int = 0


# (url, headers, json_body) -> Response; a None body is a GET.
Transport = Callable[[str, dict, 'dict | None'], 'Response']


def _parse_body(raw: str) -> dict | None:
    """A vendor that returns something other than a JSON object (empty
    body, plain text, a JSON array) parses to `None` — the adapter reads
    that as an unparseable body, never crashes on it."""
    if not raw:
        return None
    try:
        parsed = _json.loads(raw)
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


# Cloudflare fronts app.findymail.com and answers urllib's default
# `Python-urllib/3.x` User-Agent with `403 error code: 1010` (verified
# 2026-09-15 with curl -A). The finder had read that 403 as a credit refusal
# on every Findymail call since the tool was built. A named agent string and
# an explicit Accept are what a real client sends; the caller's headers win.
USER_AGENT = 'gtm-hub-finder/1.0 (+https://naironai.com)'


def default_headers(headers: dict) -> dict:
    return {'Content-Type': 'application/json', 'Accept': 'application/json',
            'User-Agent': USER_AGENT, **headers}


def retry_after_seconds(value: str | None, *, now: float | None = None) -> float | None:
    """A Retry-After header as seconds to wait: delta-seconds ('2', '1.5')
    or an HTTP date ('Wed, 21 Oct 2026 07:28:00 GMT', read against `now`,
    default the clock). None when absent or unreadable; never negative."""
    text = str(value or '').strip()
    if not text:
        return None
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, when.timestamp() - (time.time() if now is None else now))


def retry_delay(attempt: int, retry_after: str | None = None) -> float:
    """Seconds to wait before retry `attempt` (0-based): 0.5, 1, 2, 4 s plus
    up to half again of jitter; a longer Retry-After wins, capped at
    MAX_RETRY_AFTER_SECONDS."""
    backoff = min(_BASE_DELAY_SECONDS * (2 ** attempt), _MAX_DELAY_SECONDS)
    wait = backoff + random.uniform(0, backoff / 2)
    asked = retry_after_seconds(retry_after)
    if asked is not None:
        wait = max(wait, min(asked, MAX_RETRY_AFTER_SECONDS))
    return wait


def vendor_of(url: str) -> str:
    """The name a host is counted under: the label before its TLD
    (app.findymail.com -> findymail, api.prospeo.io -> prospeo)."""
    labels = (urlparse(url).hostname or '').lower().split('.')
    return labels[-2] if len(labels) >= 2 else (labels[0] or 'unknown')


def throttled() -> dict[str, int]:
    """{vendor: 429s retried and recovered from} since the process started."""
    with _THROTTLED_LOCK:
        return dict(_THROTTLED)


def throttled_since(before: dict[str, int]) -> dict[str, int]:
    """The run report's `throttled` block: what `throttled()` gained since
    `before` (a snapshot taken when the run started); vendors at 0 left out."""
    now = throttled()
    return {vendor: n - before.get(vendor, 0) for vendor, n in sorted(now.items())
            if n > before.get(vendor, 0)}


def _headers(message) -> dict:
    try:
        return {str(k).lower(): str(v) for k, v in message.items()} if message else {}
    except AttributeError:
        return {}


def count_throttled(vendor: str, n: int) -> None:
    """Adds `n` 429s that were retried and recovered from to `vendor`'s
    tally: for a caller that retries on its own after this module gave up
    (Prospeo's one wait for its minute to reset, finders.Finder._call)."""
    if n > 0:
        with _THROTTLED_LOCK:
            _THROTTLED[vendor] = _THROTTLED.get(vendor, 0) + n


def _answer(url: str, throttles: int, response: Response) -> Response:
    response.throttled = throttles
    if throttles and response.status != 429:
        count_throttled(vendor_of(url), throttles)
    return response


def urllib_transport(url: str, headers: dict, body: dict | None, *,
                     timeout: int = 60) -> Response:
    """POSTs JSON via `urllib.request`; a `None` body sends a GET instead
    (Enrow reads a search result with `GET ...?id=`, 2026-10-08).

    Returns the parsed body on 2xx AND on 4xx (a 402/423 body carries the
    refusal message the caller needs). Retries 429 and 5xx with capped,
    jittered exponential backoff (`retry_delay`), honouring Retry-After.
    Never raises: a DNS failure, a connection reset, or a timeout comes
    back as `Response(status=0, body=None, text=<error>)` so a killed
    network call reads the same shape as any other stop to the adapter
    above it. Safe to call from several threads at once.
    """
    payload = None if body is None else _json.dumps(body).encode('utf-8')
    request_headers = default_headers(headers)
    if body is None:
        request_headers.pop('Content-Type', None)
    attempt = 0
    throttles = 0
    while True:
        try:
            request = urllib.request.Request(
                url, data=payload, headers=request_headers,
                method='GET' if body is None else 'POST')
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode('utf-8', errors='replace')
                return _answer(url, throttles, Response(
                    status=response.status, body=_parse_body(raw), text=raw,
                    headers=_headers(getattr(response, 'headers', None))))
        except urllib.error.HTTPError as error:
            raw = error.read().decode('utf-8', errors='replace') if error.fp else ''
            status = error.code
            answer_headers = _headers(error.headers)
            if status in _RETRYABLE_STATUSES and attempt < _MAX_RETRIES:
                throttles += status == 429
                _sleep(retry_delay(attempt, answer_headers.get('retry-after')))
                attempt += 1
                continue
            return _answer(url, throttles, Response(status=status, body=_parse_body(raw),
                                                    text=raw, headers=answer_headers))
        except urllib.error.URLError as error:
            if attempt < _MAX_RETRIES:
                _sleep(retry_delay(attempt))
                attempt += 1
                continue
            return _answer(url, throttles, Response(status=0, body=None, text=str(error.reason)))
        except (TimeoutError, OSError) as error:
            if attempt < _MAX_RETRIES:
                _sleep(retry_delay(attempt))
                attempt += 1
                continue
            return _answer(url, throttles, Response(status=0, body=None, text=str(error)))


# ------------------------------------------------- page fetch (find path, 2026-10-05)

@dataclass
class Page:
    """One fetched web page. `url` is the final URL after redirects, which is
    how the team-page reader notices a firm that moved to a new domain."""
    status: int
    url: str
    text: str
    content_type: str = ''


PageFetcher = Callable[[str], Page]

_TEXT_TYPES = ('text/', 'application/xhtml', 'application/xml')


def _charset(content_type: str) -> str:
    for part in content_type.split(';')[1:]:
        key, _, value = part.strip().partition('=')
        if key.lower() == 'charset' and value:
            return value.strip('"\' ')
    return 'utf-8'


def _decode(raw: bytes, content_type: str) -> str:
    try:
        return raw.decode(_charset(content_type), errors='replace')
    except LookupError:                      # an unknown charset name
        return raw.decode('utf-8', errors='replace')


def urllib_get(url: str, *, timeout: int = 20, max_bytes: int = 3_000_000) -> Page:
    """GETs a page the way a browser asks for HTML. Never raises: a dead
    host, a block or a timeout is `Page(status=0 or the HTTP code, text='')`,
    so one bad site can never stop a batch. One retry on 429/5xx/no answer;
    a 404 is the site's answer and is returned at once. Non-text bodies
    (PDF, images) come back with empty text."""
    request_headers = default_headers({'Accept': 'text/html,application/xhtml+xml'})
    request_headers.pop('Content-Type', None)
    for attempt in range(2):
        retry = attempt == 0
        try:
            request = urllib.request.Request(url, headers=request_headers, method='GET')
            with urllib.request.urlopen(request, timeout=timeout) as response:
                content_type = response.headers.get('Content-Type', '') or ''
                final_url = response.geturl() or url
                status = getattr(response, 'status', 200) or 200
                if content_type and not content_type.lower().startswith(_TEXT_TYPES):
                    return Page(status=status, url=final_url, text='', content_type=content_type)
                raw = response.read(max_bytes)
                return Page(status=status, url=final_url, text=_decode(raw, content_type),
                            content_type=content_type)
        except urllib.error.HTTPError as error:
            if error.code in _RETRYABLE_STATUSES and retry:
                time.sleep(_BASE_DELAY_SECONDS)
                continue
            return Page(status=error.code, url=url, text='')
        except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException):
            if retry:
                time.sleep(_BASE_DELAY_SECONDS)
                continue
            return Page(status=0, url=url, text='')
    return Page(status=0, url=url, text='')
