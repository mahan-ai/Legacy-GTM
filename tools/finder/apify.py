"""
Apify client — the async run -> poll -> dataset path, never
`run-sync-get-dataset-items`. Two reasons, both measured: run-sync caps at
300s and a 50-profile roster run can exceed that, and only the run object
carries the bill, which the budget meter needs on every call whether it
succeeded or not.

**The bill lands after the run ends** (2026-10-14 audit, probe run
KzLvTtTmiAMs1mcum). The first read that says SUCCEEDED still shows
`usageTotalUsd` 0 and every `chargedEventCounts` at 0; the events arrive
about 3 s later and the dollar total about 10 s later. Reading at once is
why round cursor-oct14a logged $9.34 of people search against $12.38
billed, and vulnv $0.77 against $1.73. So `run_actor` re-reads a finished
run until its events and its total stop changing (at most `settle_s`), and
prices the run as its charged events times the run's own per-event prices
(`pricingInfo`), falling back to `usageTotalUsd`.

**Every run starts with a hard ceiling** (`maxTotalChargeUsd`). Without one
Apify allows a run the account's whole remaining plan (about $62 on
10-14). Callers pass what is left of their budget; a caller that names
nothing gets `DEFAULT_CEILING_USD`.

A station needs a *failed run* to stop the row with a coded reason, not an
exception to catch, so `run_actor` never raises for anything the Apify API
itself reported (a run that ended FAILED/TIMED-OUT/ABORTED, or one this
client gave up polling on). `ApifyError` is reserved for a transport failure
the retry budget couldn't survive — a burst of 5xx, a network drop mid-poll —
the one case where there truly is nothing to hand back to the station.

**Throttling is counted** (2026-10-16, find step 8 -> 16 accounts at once):
every 429 and every run start Apify refused for capacity (402
`actor-memory-limit-exceeded` / `concurrent-runs-limit-exceeded`: no run was
created, so a retry can't double-charge) is retried on the same 1/2/4/8/15 s
backoff, and the ones a call recovered from add up in `throttled`, which
`throttle_report()` hands a run report as `{"apify": n}` (absent = 0).

The token is read once at construction and never logged: retries print the
HTTP status and a trimmed response body, never the request headers.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.error
import urllib.request

from .models import ApifyRun

BASE = 'https://api.apify.com/v2'
_IN_PROGRESS = {'RUNNING', 'READY'}

# Apify may refuse a ceiling under an actor's `minimalMaxTotalChargeUsd`;
# the highest among ours is company-employees' $0.05 (read 2026-10-14).
MIN_CEILING_USD = 0.05
# For a caller that names no ceiling (rank, roster, referrals): bounded,
# and well above the dearest single run the finder makes (an X pull, $0.145).
DEFAULT_CEILING_USD = 5.0
# A run start Apify refused because the account is full right now (HTTP 402,
# docs.apify.com/api/client/python/docs/concepts/retries): it clears as other
# runs finish, so it is retried like a 429, never read as a bad request.
CAPACITY_REFUSALS = frozenset({'actor-memory-limit-exceeded', 'concurrent-runs-limit-exceeded'})


def _error_type(raw: str) -> str | None:
    """`error.type` of an Apify error body (`{"error": {"type": ...}}`)."""
    try:
        return (json.loads(raw).get('error') or {}).get('type')
    except (ValueError, AttributeError):
        return None


class ApifyError(RuntimeError):
    """A transport failure the retry budget couldn't beat. Never raised for
    a run the API itself completed, however it ended — see `run_actor`."""


def run_cost(run: dict) -> tuple[float, dict]:
    """(usd, chargedEventCounts) for one run object: the charged events times
    the run's own per-event prices when the actor is pay-per-event and every
    charged event has a flat price, else `usageTotalUsd`."""
    events = {k: v for k, v in (run.get('chargedEventCounts') or {}).items()
              if isinstance(v, (int, float))}
    usage = float(run.get('usageTotalUsd') or 0.0)
    pricing = run.get('pricingInfo') or {}
    prices = (pricing.get('pricingPerEvent') or {}).get('actorChargeEvents') or {}
    charged = {k: n for k, n in events.items() if n}
    if pricing.get('pricingModel') == 'PAY_PER_EVENT' and charged and all(
            isinstance((prices.get(k) or {}).get('eventPriceUsd'), (int, float)) for k in charged):
        return round(sum(n * prices[k]['eventPriceUsd'] for k, n in charged.items()), 6), events
    return usage, events


def _flat_priced(run: dict) -> bool:
    """A pay-per-event run whose charged events all have a flat price:
    `run_cost` prices it from its events, never from `usageTotalUsd`."""
    pricing = run.get('pricingInfo') or {}
    prices = (pricing.get('pricingPerEvent') or {}).get('actorChargeEvents') or {}
    charged = [k for k, n in (run.get('chargedEventCounts') or {}).items() if n]
    return pricing.get('pricingModel') == 'PAY_PER_EVENT' and bool(charged) and all(
        isinstance((prices.get(k) or {}).get('eventPriceUsd'), (int, float)) for k in charged)


def _settled(run: dict, before: tuple | None) -> bool:
    """Has this run's bill landed? A charge is showing and it did not move
    since the previous read. For a run `run_cost` prices from its events
    (`_flat_priced`) only the events count: they land about 3 s after the
    run ends, the dollar total about 10 s, and waiting for the total cost
    ~7 s a run for nothing (2026-10-14 review). Otherwise a non-zero event
    (or any total, for an actor that is not pay-per-event) and a total,
    both unchanged."""
    events = run.get('chargedEventCounts') or {}
    usage = float(run.get('usageTotalUsd') or 0.0)
    if _flat_priced(run):
        return before is not None and before[0] == events
    ppe = (run.get('pricingInfo') or {}).get('pricingModel') == 'PAY_PER_EVENT'
    showing = usage > 0 and (any(events.values()) or not ppe)
    return showing and before == (events, usage)


def charge_ceiling(apify, budget) -> dict:
    """`run_actor` keyword for a run's hard ceiling: what is left of
    `budget`. Only a client that takes one (`ApifyClient`) gets it; the
    fixture and treg stand-ins bill nothing and predate the argument."""
    if not getattr(apify, 'takes_max_charge', False):
        return {}
    return {'max_charge_usd': budget.cap_usd - budget.spent_usd}


class ApifyClient:
    takes_max_charge = True

    def __init__(self, token: str | None = None, *, poll_s: float = 5.0,
                 timeout_s: int = 900, settle_s: float = 25.0,
                 settle_poll_s: float = 2.5) -> None:
        self._token = token or os.environ.get('APIFY_TOKEN')
        if not self._token:
            raise ApifyError('APIFY_TOKEN is not set')
        self.poll_s = poll_s
        self.timeout_s = timeout_s
        self.settle_s = settle_s
        self.settle_poll_s = settle_poll_s
        # 429s / capacity refusals retried and recovered from (the pulls run
        # in threads, so the count is locked)
        self.throttled = 0
        self._throttle_lock = threading.Lock()

    def throttle_report(self) -> dict:
        """The run report's `throttled` entry for Apify: `{"apify": n}`, or
        `{}` when nothing was throttled (absent = 0)."""
        return {'apify': self.throttled} if self.throttled else {}

    # ---------------------------------------------------------------- transport

    def _request(self, method: str, path: str, body=None, *, retries: int = 5):
        """429, a capacity refusal (`CAPACITY_REFUSALS`) and 5xx get an
        exponential backoff (1/2/4/8/15 s) across 5 attempts; any other HTTP
        error means we sent something wrong and retrying just sends it wrong
        again, so that raises immediately. The 429s and refusals of a call
        that then succeeds are added to `throttled`."""
        data = json.dumps(body).encode() if body is not None else None
        last = ''
        throttles = 0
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
                    answer = json.load(resp)
                if throttles:
                    with self._throttle_lock:
                        self.throttled += throttles
                return answer
            except urllib.error.HTTPError as e:
                raw = e.read().decode()
                detail = raw[:300]
                throttled = e.code == 429 or (e.code == 402 and _error_type(raw) in CAPACITY_REFUSALS)
                if throttled or e.code >= 500:
                    throttles += throttled
                    last = f'{e.code}: {detail}'
                    time.sleep(min(2 ** attempt, 15))
                    continue
                raise ApifyError(f'{method} {path} -> {e.code}: {detail}') from None
            except Exception as e:  # network blip
                last = str(e)
                time.sleep(min(2 ** attempt, 15))
        raise ApifyError(f'{method} {path} failed after {retries} attempts: {last}')

    # -------------------------------------------------------------------- runs

    def _settle(self, run_id: str | None, run: dict) -> dict:
        """Re-read a finished run every `settle_poll_s` until `_settled`, for
        at most `settle_s`; the last read wins (a transport failure here
        keeps the read before it). A run that truly charged nothing (a bad
        company slug) never shows a charge, so it waits the full window."""
        end = time.monotonic() + self.settle_s
        before = None
        while not _settled(run, before) and time.monotonic() < end:
            before = (run.get('chargedEventCounts') or {}, float(run.get('usageTotalUsd') or 0.0))
            time.sleep(self.settle_poll_s)
            try:
                run = self._request('GET', f'/actor-runs/{run_id}')['data']
            except ApifyError:
                break
        return run

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None,
                  max_charge_usd: float | None = None) -> ApifyRun:
        """Start the actor with `maxTotalChargeUsd` = `max_charge_usd`
        (never under `MIN_CEILING_USD`; `DEFAULT_CEILING_USD` when None), poll
        `actor-runs/<id>` until it leaves RUNNING/READY, settle its bill,
        then read its dataset with `clean=true`.

        `actor` uses `~` as the owner separator in the URL path
        (`harvestapi~linkedin-company-employees`) — a bare `/` 404s, so this
        translates it rather than asking every caller to remember.
        """
        limit = timeout_s if timeout_s is not None else self.timeout_s
        deadline = time.monotonic() + limit
        path = actor.replace('/', '~')
        ceiling = DEFAULT_CEILING_USD if max_charge_usd is None else max_charge_usd
        ceiling = max(MIN_CEILING_USD, ceiling)

        try:
            started = self._request(
                'POST', f'/acts/{path}/runs?maxTotalChargeUsd={ceiling:.4f}', input)['data']
        except ApifyError as e:
            return ApifyRun(actor=actor, status='ERROR', items=[], usd=0.0, error=str(e))

        run_id = started.get('id')
        dataset_id = started.get('defaultDatasetId')
        run = started
        status = started.get('status') or 'RUNNING'

        def ended(status: str, error: str | None = None, items: list | None = None) -> ApifyRun:
            usd, events = run_cost(run)
            return ApifyRun(actor=actor, status=status, items=items or [], usd=usd,
                            run_id=run_id, error=error, events=events)

        while status in _IN_PROGRESS:
            if time.monotonic() > deadline:
                return ended('TIMED-OUT', f'poll exceeded {limit}s')
            time.sleep(self.poll_s)
            try:
                run = self._request('GET', f'/actor-runs/{run_id}')['data']
            except ApifyError as e:
                return ended('ERROR', str(e))
            status = run.get('status') or 'ERROR'
            dataset_id = run.get('defaultDatasetId') or dataset_id

        run = self._settle(run_id, run)
        if status != 'SUCCEEDED':
            return ended(status, f'run ended {status}')

        try:
            items = self._request('GET', f'/datasets/{dataset_id}/items?clean=true&format=json')
        except ApifyError as e:
            return ended('ERROR', str(e))
        return ended('SUCCEEDED', items=items if isinstance(items, list) else [])
