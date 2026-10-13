#!/usr/bin/env python3
"""A stdlib-only drop-in for `$GSHEETS_BIN` (see `tools/planner/sheet.py`
`GsheetsCLI`) on the Cursor cloud VM, which has no `~/bin/gsheets` and no
Google login. Same two subcommands that binary is actually called with,
same stdout shapes:

    gsheets_oauth.py get SPREADSHEET_ID RANGE
    gsheets_oauth.py update SPREADSHEET_ID RANGE '[["v"]]'

Auth is an OAuth refresh-token flow as crm@naironai.com, stdlib `urllib`
only (no `google-auth`, no `googleapiclient` — those aren't on the Cursor
VM). Credentials come from GSHEETS_CLIENT_ID / GSHEETS_CLIENT_SECRET /
GSHEETS_REFRESH_TOKEN; if any is missing, this falls back to the laptop's
own token file (~/.config/gcp/crm-bot-token.json) so the whole thing can be
exercised without Cursor secrets at all. Never print or log a token or
secret value, including in an error: errors surface the HTTP status plus
Google's own `error.status`/`error.message` (or, for the OAuth endpoint,
its short `error` code) — never the raw body, which could echo back part
of what was sent.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

TOKEN_URL = 'https://oauth2.googleapis.com/token'
SHEETS_BASE = 'https://sheets.googleapis.com/v4/spreadsheets'
LOCAL_TOKEN_FILE = os.path.expanduser('~/.config/gcp/crm-bot-token.json')
MAX_ATTEMPTS = 4
TIMEOUT = 30


class AuthError(RuntimeError):
    """Credentials missing, or the refresh-token call failed. The message
    is always safe to print — see module docstring."""


class SheetsError(RuntimeError):
    """A Sheets API call failed. The message is always safe to print."""


# --------------------------------------------------------------- credentials

def _local_creds() -> dict | None:
    """Reads the laptop's crm@ token file (same one `~/bin/gsheets` uses) so
    this can be run and tested without Cursor secrets. Returns None, never
    raises, on anything short of a usable set of fields — the caller decides
    what "no credentials" means."""
    if not os.path.exists(LOCAL_TOKEN_FILE):
        return None
    try:
        with open(LOCAL_TOKEN_FILE) as f:
            doc = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    if not all(doc.get(k) for k in ('client_id', 'client_secret', 'refresh_token')):
        return None
    return {
        'client_id': doc['client_id'],
        'client_secret': doc['client_secret'],
        'refresh_token': doc['refresh_token'],
        'token_uri': doc.get('token_uri') or TOKEN_URL,
    }


def creds() -> dict:
    """Env vars win when all three are set; otherwise the local token file.
    Raises AuthError (never a value) when neither is usable."""
    env = {
        'client_id': os.environ.get('GSHEETS_CLIENT_ID'),
        'client_secret': os.environ.get('GSHEETS_CLIENT_SECRET'),
        'refresh_token': os.environ.get('GSHEETS_REFRESH_TOKEN'),
    }
    if all(env.values()):
        env['token_uri'] = TOKEN_URL
        return env
    local = _local_creds()
    if local:
        return local
    raise AuthError(
        'no credentials: set GSHEETS_CLIENT_ID/GSHEETS_CLIENT_SECRET/GSHEETS_REFRESH_TOKEN, '
        f'or create {LOCAL_TOKEN_FILE}')


# --------------------------------------------------------------------- http

def _error_detail(data: dict) -> str:
    """Google's `error.status`/`error.message` (Sheets) or its short
    `error` code (the OAuth token endpoint) — never `error_description` or
    any other field, since those can echo back part of the request."""
    err = data.get('error') if isinstance(data, dict) else None
    if isinstance(err, dict):
        return (err.get('status') or err.get('message') or '').strip()
    if isinstance(err, str):
        return err.strip()
    return ''


def _retry_sleep(attempt: int) -> None:
    time.sleep(min(8.0, (2 ** attempt) + random.random()))


def _request(method: str, url: str, headers: dict | None = None,
              body: bytes | None = None) -> tuple[int, bytes]:
    """One HTTP call, retried on 429/5xx with jittered backoff (up to
    MAX_ATTEMPTS total tries). Returns (status, body) either way — callers
    read `data['error']` themselves rather than catching HTTPError."""
    last_exc: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            raw = e.read()
            if (e.code == 429 or e.code >= 500) and attempt < MAX_ATTEMPTS - 1:
                _retry_sleep(attempt)
                continue
            return e.code, raw
        except urllib.error.URLError as e:
            last_exc = e
            if attempt < MAX_ATTEMPTS - 1:
                _retry_sleep(attempt)
                continue
    raise SheetsError(f'unreachable ({type(last_exc).__name__ if last_exc else "URLError"})')


def _parse_json(raw: bytes) -> dict:
    try:
        return json.loads(raw or b'{}')
    except json.JSONDecodeError:
        return {}


def access_token(c: dict) -> str:
    """Exchanges the refresh token for an access token. No caching — this
    process runs once per `gsheets` call, same as the binary it replaces."""
    form = urllib.parse.urlencode({
        'client_id': c['client_id'],
        'client_secret': c['client_secret'],
        'refresh_token': c['refresh_token'],
        'grant_type': 'refresh_token',
    }).encode()
    status, raw = _request(
        'POST', c.get('token_uri') or TOKEN_URL,
        headers={'Content-Type': 'application/x-www-form-urlencoded'}, body=form)
    data = _parse_json(raw)
    token = data.get('access_token')
    if not (200 <= status < 300) or not token:
        detail = _error_detail(data)
        raise AuthError(f'token refresh failed: http {status}' + (f' ({detail})' if detail else ''))
    return token


# ------------------------------------------------------------------ sheets v4

def _values_url(sheet_id: str, a1: str) -> str:
    return f'{SHEETS_BASE}/{urllib.parse.quote(sheet_id, safe="")}/values/{urllib.parse.quote(a1, safe="")}'


def sheets_get(sheet_id: str, a1: str, token: str) -> list:
    """One `values.get`. Rows come back RAGGED, same as the API always
    returns them — callers must index defensively, same as `GsheetsCLI`."""
    status, raw = _request('GET', _values_url(sheet_id, a1),
                            headers={'Authorization': f'Bearer {token}'})
    data = _parse_json(raw)
    if not (200 <= status < 300):
        detail = _error_detail(data)
        raise SheetsError(f'get failed: http {status}' + (f' ({detail})' if detail else ''))
    return data.get('values', [])


def sheets_update(sheet_id: str, a1: str, values: list, token: str) -> dict:
    """One `values.update`, USER_ENTERED — matches `~/bin/gsheets update`."""
    url = _values_url(sheet_id, a1) + '?valueInputOption=USER_ENTERED'
    body = json.dumps({'values': values}).encode()
    status, raw = _request('PUT', url, headers={
        'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}, body=body)
    data = _parse_json(raw)
    if not (200 <= status < 300):
        detail = _error_detail(data)
        raise SheetsError(f'update failed: http {status}' + (f' ({detail})' if detail else ''))
    return data


# ------------------------------------------------------------------------ cli

def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print('usage: gsheets_oauth.py get|update SPREADSHEET_ID RANGE [VALUES_JSON]', file=sys.stderr)
        return 1
    cmd, args = argv[0], argv[1:]
    if cmd == 'get' and len(args) < 2:
        print('usage: gsheets_oauth.py get SPREADSHEET_ID RANGE', file=sys.stderr)
        return 1
    if cmd == 'update' and len(args) < 3:
        print('usage: gsheets_oauth.py update SPREADSHEET_ID RANGE VALUES_JSON', file=sys.stderr)
        return 1
    if cmd not in ('get', 'update'):
        print(f'gsheets_oauth: unknown command {cmd!r} (only get and update are implemented)', file=sys.stderr)
        return 1
    try:
        token = access_token(creds())
        if cmd == 'get':
            values = sheets_get(args[0], args[1], token)
            json.dump(values, sys.stdout, indent=1)
            print()
        else:
            values = json.loads(args[2])
            out = sheets_update(args[0], args[1], values, token)
            print('updated', out.get('updatedCells'), 'cells')
    except (AuthError, SheetsError) as e:
        print(f'gsheets_oauth: {e}', file=sys.stderr)
        return 1
    except json.JSONDecodeError:
        print('gsheets_oauth: VALUES_JSON is not valid JSON', file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001 — a raw traceback could echo a header value
        print(f'gsheets_oauth: unexpected error ({type(e).__name__})', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
