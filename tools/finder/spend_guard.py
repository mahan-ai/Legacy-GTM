"""
tools/finder/spend_guard.py — can a round start without running out of
money halfway? Two free balance reads, before any account is searched
(2026-10-16 parallelization plan, gap 6):

- **Apify** (`GET /v2/users/me/limits`): what is left of this cycle's
  monthly cap. Under `APIFY_MIN_USD` is a **refuse**: once the cap is spent
  every Apify run fails until the cycle resets, the prod reply agent's
  included (the plan put $36 at about 5 rounds, so ~$7 a round).
- **Findymail** (`GET /api/credits`): `has_capacity` false (or a balance at
  or under 0) is a **warn**, never a refuse. The email waterfall simply
  skips a vendor that refuses (Luka 2026-10-16: "as long as it works").

A read that fails (no key, a network error, an unexpected answer) is a warn
line, never a refuse: a flaky balance API must not block a round. The reads
and their parsing are `tools/planner/daily_review.py`'s, so the daily review
and this guard can never disagree about a balance.

Callers: `context/process/workflows/batch/find.sh` (the CLI, before the
first account) and the Cursor round's `batch.py check` (`check()`).

    python3 -m tools.finder.spend_guard      # one line per finding; exit 1 on a refuse

Never prints a key: only vendor names, dollar amounts and HTTP statuses.
"""
from __future__ import annotations

import argparse
import os
import sys

from tools.planner.daily_review import BALANCE_READS, _http, load_env, parse_balance

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# Under this much left of Apify's monthly cap, a round does not start.
APIFY_MIN_USD = 10.0


def _read(vendor: str, env: dict, http) -> tuple[dict, dict | None]:
    """(daily_review's parsed balance, the raw body) for one vendor."""
    key_name, method, url, headers, body = BALANCE_READS[vendor]
    key = env.get(key_name)
    if not key:
        return {'ok': False, 'value': None, 'detail': f'{key_name} not set'}, None
    try:
        status, parsed, error = http(method, url, headers(key), body)
    except Exception as e:  # noqa: BLE001 — a reader that raised is a failed read, never a refuse
        status, parsed, error = None, None, f'{type(e).__name__}: {str(e)[:120]}'
    return parse_balance(vendor, status, parsed, error), parsed if isinstance(parsed, dict) else None


def _apify(env: dict, http, out: dict) -> None:
    bal, body = _read('apify', env, http)
    if not bal['ok']:
        out['warn'].append(f"Apify balance not read ({bal['detail']}); not blocking")
        return
    left = out['apify_left_usd'] = bal['value']
    if left < APIFY_MIN_USD:
        cycle = (((body or {}).get('data') or {}).get('monthlyUsageCycle') or {}).get('endAt') or ''
        resets = f', resets {cycle[:10]}' if cycle else ''
        out['refuse'].append(f"Apify has ${left:.2f} left of this cycle's cap (under ${APIFY_MIN_USD:g}"
                             f"{resets}): raise the cap at console.apify.com or wait for the reset")


def _findymail(env: dict, http, out: dict) -> None:
    bal, body = _read('findymail', env, http)
    if not bal['ok']:
        out['warn'].append(f"Findymail balance not read ({bal['detail']}); the waterfall skips it if it refuses")
        return
    flag = (body or {}).get('has_capacity')
    capacity = out['findymail_has_capacity'] = flag is not False and bal['value'] > 0
    if not capacity:
        out['warn'].append(f"Findymail has no capacity (balance {bal['value']:g}"
                           f"{', has_capacity false' if flag is False else ''}): the waterfall skips it")


def check(env: dict | None = None, http=None) -> dict:
    """{'ok', 'apify_left_usd', 'findymail_has_capacity', 'refuse', 'warn'}.
    `ok` is False only when `refuse` holds a line. `env` defaults to the
    repo's `.env` under the process env; `http` to daily_review's reader,
    `(method, url, headers, body) -> (status, parsed body, error)`."""
    env = load_env(ROOT) if env is None else env
    http = http or _http
    out = {'ok': True, 'apify_left_usd': None, 'findymail_has_capacity': None, 'refuse': [], 'warn': []}
    _apify(env, http, out)
    _findymail(env, http, out)
    out['ok'] = not out['refuse']
    return out


def main(argv: list[str] | None = None, *, env: dict | None = None, http=None) -> int:
    argparse.ArgumentParser(
        prog='python3 -m tools.finder.spend_guard',
        description='Refuse a round when Apify has under $10 left; warn when Findymail has no capacity. '
                    'Exit 1 on a refuse.').parse_args(argv)
    got = check(env, http)
    for line in got['refuse']:
        print(f'spend guard: REFUSE {line}')
    for line in got['warn']:
        print(f'spend guard: warn {line}')
    if got['ok']:
        left = got['apify_left_usd']
        print('spend guard: ok (Apify ' + (f'${left:.2f} left' if left is not None else 'not read')
              + {True: ', Findymail has capacity', False: ', Findymail skipped', None: ''}[
                  got['findymail_has_capacity']] + ')')
    return 0 if got['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
