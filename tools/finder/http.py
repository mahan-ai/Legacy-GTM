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
"""
from __future__ import annotations

import json as _json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

# 429 and 5xx are worth a retry (a vendor's own rate limit or a blip); every
# other status is the vendor's actual answer and is returned as-is,
# including the 4xx bodies that carry the refusal message finders.py needs
# to read (a 402/423 body, not just its status, is what tells a "credits"
# refusal apart from any other 4xx).
_RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})
_MAX_RETRIES = 4
_BASE_DELAY_SECONDS = 0.5
_MAX_DELAY_SECONDS = 8.0


@dataclass
class Response:
    status: int
    body: dict | None
    text: str


Transport = Callable[[str, dict, dict], 'Response']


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


def urllib_transport(url: str, headers: dict, body: dict, *, timeout: int = 60) -> Response:
    """POSTs JSON via `urllib.request`.

    Returns the parsed body on 2xx AND on 4xx (a 402/423 body carries the
    refusal message the caller needs). Retries 429 and 5xx with capped
    exponential backoff. Never raises: a DNS failure, a connection reset, or
    a timeout comes back as `Response(status=0, body=None, text=<error>)`
    so a killed network call reads the same shape as any other stop to the
    adapter above it.
    """
    payload = _json.dumps(body).encode('utf-8')
    request_headers = default_headers(headers)
    attempt = 0
    while True:
        try:
            request = urllib.request.Request(
                url, data=payload, headers=request_headers, method='POST')
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode('utf-8', errors='replace')
                return Response(status=response.status, body=_parse_body(raw), text=raw)
        except urllib.error.HTTPError as error:
            raw = error.read().decode('utf-8', errors='replace') if error.fp else ''
            status = error.code
            if status in _RETRYABLE_STATUSES and attempt < _MAX_RETRIES:
                time.sleep(min(_BASE_DELAY_SECONDS * (2 ** attempt), _MAX_DELAY_SECONDS))
                attempt += 1
                continue
            return Response(status=status, body=_parse_body(raw), text=raw)
        except urllib.error.URLError as error:
            if attempt < _MAX_RETRIES:
                time.sleep(min(_BASE_DELAY_SECONDS * (2 ** attempt), _MAX_DELAY_SECONDS))
                attempt += 1
                continue
            return Response(status=0, body=None, text=str(error.reason))
        except (TimeoutError, OSError) as error:
            if attempt < _MAX_RETRIES:
                time.sleep(min(_BASE_DELAY_SECONDS * (2 ** attempt), _MAX_DELAY_SECONDS))
                attempt += 1
                continue
            return Response(status=0, body=None, text=str(error))
