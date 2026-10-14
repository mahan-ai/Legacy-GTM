"""
tools/finder/treg.py — the treg.to client: one token, many data vendors.

treg (treg.to) is a metered proxy: `POST/GET https://treg.to/call/<endpoint id>`
with our token, and it injects the vendor's key server-side and relays the
vendor's own answer verbatim. We pay per call at the vendor's rate from a
prepaid balance. Research and the 2026-10-13 hand tests:
`context/research/treg-people-search-2026-10-13.md`, `treg-bakeoff-plan-2026-10-13.md`.

Every call carries:
- `Cache-Control: no-cache` (a live answer, never treg's archive; the team's
  archive is also switched off, 2026-10-13),
- `X-Treg-Route-Max-Cost` (a hard per-call ceiling: treg refuses, $0, above it),
- `Idempotency-Key` (a retry never pays twice).

Every call is appended to a JSONL log (endpoint, tag, status, cost from
`X-Treg-Cost-Micro`, latency, call id), so spend is read from treg's own
numbers, never estimated.

Retries: treg's own overload ("database pool is saturated", HTTP 503 with
`treg_saturated`) and 429 are retried with backoff. A vendor's own error
(4xx/5xx relayed verbatim) and `provider_capacity_unavailable` (treg's
account at that vendor is empty) are NOT retried: the caller falls through
to its next source, the way the email waterfall treats a refusal.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass

BASE = 'https://treg.to'
_RETRY_WAITS = (2, 5, 10)
# A dropped connection (DNS / reset: status 0) waits longer: the operator
# machine lost DNS twice for minutes on 2026-10-13 (15:21, 16:32)
_TRANSPORT_WAITS = (2, 5, 15, 30, 60)


@dataclass
class TregResponse:
    endpoint: str
    status: int                 # vendor/treg HTTP status; 0 = no answer at all
    body: object                # parsed JSON (dict or list), or None
    text: str
    cost_usd: float = 0.0
    ms: int = 0
    call_id: str | None = None
    treg_error: bool = False    # treg's own refusal (X-Treg-Error: 1), not the vendor's
    kind: str = ''              # '' | 'saturated' | 'capacity' | 'balance' | 'max_cost' | 'transport'

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and not self.treg_error


class TregClient:
    """Thread-safe. `spent_usd` sums treg's own per-call charges."""

    def __init__(self, token: str, org: str | None = None, *, base: str = BASE,
                 log_path: str | None = None, max_cost_usd: float = 0.30,
                 timeout_s: int = 90, cap_usd: float | None = None) -> None:
        self.token = token
        self.org = org
        self.base = base.rstrip('/')
        self.log_path = log_path
        self.max_cost_usd = max_cost_usd
        self.timeout_s = timeout_s
        self.cap_usd = cap_usd
        self._lock = threading.Lock()
        self.spent_usd = 0.0
        self.calls = 0
        self.by_endpoint: dict[str, dict] = {}

    @classmethod
    def from_env(cls, **kwargs) -> 'TregClient | None':
        token = os.environ.get('TREG_TOKEN')
        if not token:
            return None
        return cls(token, os.environ.get('TREG_ORG'), **kwargs)

    # ------------------------------------------------------------------ call

    def call(self, endpoint: str, *, method: str = 'GET', query: dict | None = None,
             body: dict | None = None, tag: str = '', max_cost_usd: float | None = None,
             headers: dict | None = None) -> TregResponse:
        if self.cap_usd is not None and self.spent_usd >= self.cap_usd:
            return self._log(TregResponse(endpoint, 402, None, 'run cap reached',
                                          treg_error=True, kind='balance'), tag)
        url = f'{self.base}/call/{endpoint}'
        if query:
            url += '?' + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
        sent = {
            'X-Treg-Token': self.token,
            'Cache-Control': 'no-cache',
            'X-Treg-Route-Max-Cost': f'{max_cost_usd or self.max_cost_usd:.4f}',
            'Idempotency-Key': str(uuid.uuid4()),
        }
        if self.org:
            sent['X-Treg-Org'] = self.org
        sent.update(headers or {})
        data = None
        if body is not None:
            data = json.dumps(body).encode('utf-8')
            sent['Content-Type'] = 'application/json'
        response = None
        attempt = 0
        while True:
            response = self._once(endpoint, url, method, sent, data)
            waits = _TRANSPORT_WAITS if response.kind == 'transport' else _RETRY_WAITS
            if response.kind not in ('saturated', 'rate_limited', 'transport') or attempt >= len(waits):
                break
            time.sleep(waits[attempt])
            attempt += 1
        return self._log(response, tag)

    def _once(self, endpoint, url, method, headers, data) -> TregResponse:
        started = time.monotonic()
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as r:
                status, hdrs, raw = r.status, r.headers, r.read()
        except urllib.error.HTTPError as error:
            status, hdrs, raw = error.code, error.headers, error.read()
        except Exception as error:  # DNS, reset, timeout: an answer of its own kind
            return TregResponse(endpoint, 0, None, str(error)[:300],
                                ms=int((time.monotonic() - started) * 1000), kind='transport')
        ms = int((time.monotonic() - started) * 1000)
        text = raw.decode('utf-8', errors='replace')
        try:
            parsed = json.loads(text) if text else None
        except ValueError:
            parsed = None
        cost_micro = hdrs.get('X-Treg-Cost-Micro') if hdrs else None
        treg_error = bool(hdrs and hdrs.get('X-Treg-Error') == '1')
        kind = ''
        if isinstance(parsed, dict):
            if parsed.get('treg_saturated'):
                kind, treg_error = 'saturated', True
            elif parsed.get('error') == 'provider_capacity_unavailable':
                kind, treg_error = 'capacity', True
            elif parsed.get('error') == 'route_max_cost':
                kind, treg_error = 'max_cost', True
            elif status == 402 and 'balance_micro' in parsed:
                kind, treg_error = 'balance', True
        if status == 429 and not kind:
            kind = 'rate_limited'
        return TregResponse(endpoint, status, parsed, text, cost_usd=int(cost_micro or 0) / 1e6,
                            ms=ms, call_id=hdrs.get('X-Treg-Call-Id') if hdrs else None,
                            treg_error=treg_error, kind=kind)

    def _log(self, response: TregResponse, tag: str) -> TregResponse:
        with self._lock:
            self.spent_usd += response.cost_usd
            self.calls += 1
            stats = self.by_endpoint.setdefault(response.endpoint, {
                'calls': 0, 'usd': 0.0, 'ok': 0, 'errors': 0, 'treg_errors': 0, 'ms': []})
            stats['calls'] += 1
            stats['usd'] += response.cost_usd
            stats['ok' if response.ok else ('treg_errors' if response.treg_error else 'errors')] += 1
            stats['ms'].append(response.ms)
            if self.log_path:
                os.makedirs(os.path.dirname(self.log_path) or '.', exist_ok=True)
                with open(self.log_path, 'a') as f:
                    f.write(json.dumps({
                        'ts': time.strftime('%Y-%m-%dT%H:%M:%S'), 'endpoint': response.endpoint,
                        'tag': tag, 'status': response.status, 'usd': response.cost_usd,
                        'ms': response.ms, 'call_id': response.call_id,
                        'treg_error': response.treg_error, 'kind': response.kind}) + '\n')
        return response

    def summary(self) -> dict:
        with self._lock:
            out = {}
            for endpoint, s in sorted(self.by_endpoint.items()):
                ms = sorted(s['ms'])
                out[endpoint] = {
                    'calls': s['calls'], 'usd': round(s['usd'], 4), 'ok': s['ok'],
                    'errors': s['errors'], 'treg_errors': s['treg_errors'],
                    'p50_ms': ms[len(ms) // 2] if ms else None,
                    'p95_ms': ms[min(len(ms) - 1, int(len(ms) * 0.95))] if ms else None}
            return {'spent_usd': round(self.spent_usd, 4), 'calls': self.calls, 'by_endpoint': out}
