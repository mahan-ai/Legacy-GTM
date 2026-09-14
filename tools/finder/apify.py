"""
Apify client — the async run -> poll -> dataset path, never
`run-sync-get-dataset-items`. Two reasons, both measured: run-sync caps at
300s and a 50-profile roster run can exceed that, and only the run object
carries `usageTotalUsd`, which the budget meter needs on every call whether
it succeeded or not.

A station needs a *failed run* to stop the row with a coded reason, not an
exception to catch, so `run_actor` never raises for anything the Apify API
itself reported (a run that ended FAILED/TIMED-OUT/ABORTED, or one this
client gave up polling on). `ApifyError` is reserved for a transport failure
the retry budget couldn't survive — a burst of 5xx, a network drop mid-poll —
the one case where there truly is nothing to hand back to the station.

The token is read once at construction and never logged: retries print the
HTTP status and a trimmed response body, never the request headers.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from .models import ApifyRun

BASE = 'https://api.apify.com/v2'
_IN_PROGRESS = {'RUNNING', 'READY'}


class ApifyError(RuntimeError):
    """A transport failure the retry budget couldn't beat. Never raised for
    a run the API itself completed, however it ended — see `run_actor`."""


class ApifyClient:
    def __init__(self, token: str | None = None, *, poll_s: float = 5.0,
                 timeout_s: int = 900) -> None:
        self._token = token or os.environ.get('APIFY_TOKEN')
        if not self._token:
            raise ApifyError('APIFY_TOKEN is not set')
        self.poll_s = poll_s
        self.timeout_s = timeout_s

    # ---------------------------------------------------------------- transport

    def _request(self, method: str, path: str, body=None, *, retries: int = 5):
        """Exactly the retry shape in `tools/ingest/attio.py`: 429 and 5xx
        get an exponential backoff capped at 15s across 5 attempts; any
        other HTTP error means we sent something wrong and retrying just
        sends it wrong again, so that raises immediately."""
        data = json.dumps(body).encode() if body is not None else None
        last = ''
        for attempt in range(retries):
            req = urllib.request.Request(
                f'{BASE}{path}',
                method=method,
                data=data,
                headers={
                    'Authorization': f'Bearer {self._token}',
                    'Content-Type': 'application/json',
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    return json.load(resp)
            except urllib.error.HTTPError as e:
                detail = e.read().decode()[:300]
                if e.code == 429 or e.code >= 500:
                    last = f'{e.code}: {detail}'
                    time.sleep(min(2 ** attempt, 15))
                    continue
                raise ApifyError(f'{method} {path} -> {e.code}: {detail}') from None
            except Exception as e:  # network blip
                last = str(e)
                time.sleep(min(2 ** attempt, 15))
        raise ApifyError(f'{method} {path} failed after {retries} attempts: {last}')

    # -------------------------------------------------------------------- runs

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None) -> ApifyRun:
        """Start the actor, poll `actor-runs/<id>` until it leaves
        RUNNING/READY, then read its dataset with `clean=true`.

        `actor` uses `~` as the owner separator in the URL path
        (`harvestapi~linkedin-company-employees`) — a bare `/` 404s, so this
        translates it rather than asking every caller to remember.
        """
        deadline = time.monotonic() + (timeout_s if timeout_s is not None else self.timeout_s)
        path = actor.replace('/', '~')

        try:
            started = self._request('POST', f'/acts/{path}/runs', input)['data']
        except ApifyError as e:
            return ApifyRun(actor=actor, status='ERROR', items=[], usd=0.0, error=str(e))

        run_id = started.get('id')
        dataset_id = started.get('defaultDatasetId')
        status = started.get('status') or 'RUNNING'
        usd = float(started.get('usageTotalUsd') or 0.0)

        while status in _IN_PROGRESS:
            if time.monotonic() > deadline:
                return ApifyRun(actor=actor, status='TIMED-OUT', items=[], usd=usd,
                                 run_id=run_id,
                                 error=f'poll exceeded {timeout_s if timeout_s is not None else self.timeout_s}s')
            time.sleep(self.poll_s)
            try:
                run = self._request('GET', f'/actor-runs/{run_id}')['data']
            except ApifyError as e:
                return ApifyRun(actor=actor, status='ERROR', items=[], usd=usd,
                                 run_id=run_id, error=str(e))
            status = run.get('status') or 'ERROR'
            usd = float(run.get('usageTotalUsd') or usd)
            dataset_id = run.get('defaultDatasetId') or dataset_id

        if status != 'SUCCEEDED':
            return ApifyRun(actor=actor, status=status, items=[], usd=usd, run_id=run_id,
                             error=f'run ended {status}')

        try:
            items = self._request('GET', f'/datasets/{dataset_id}/items?clean=true&format=json')
        except ApifyError as e:
            return ApifyRun(actor=actor, status='ERROR', items=[], usd=usd, run_id=run_id,
                             error=str(e))
        if not isinstance(items, list):
            items = []
        return ApifyRun(actor=actor, status='SUCCEEDED', items=items, usd=usd, run_id=run_id)
