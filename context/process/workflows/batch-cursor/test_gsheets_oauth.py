"""Offline tests for gsheets_oauth.py: mocked urllib, no network, no secrets.

    python3 context/process/workflows/batch-cursor/test_gsheets_oauth.py
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location('gsheets_oauth', os.path.join(HERE, 'gsheets_oauth.py'))
gsheets_oauth = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gsheets_oauth)

FAILURES: list[str] = []
_REAL_URLOPEN = urllib.request.urlopen


def check(label, got, want):
    if got != want:
        FAILURES.append(f'{label}: got {got!r}, want {want!r}')


# -------------------------------------------------------------------- fakes

class FakeResponse:
    def __init__(self, status: int, body: bytes):
        self.status = status
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def fake_urlopen(calls: list, responses: list):
    """Serves `responses` (list of (status, body_bytes)) to successive
    urlopen calls, in order, and records every request object in `calls`.
    A status >= 400 is raised as HTTPError, exactly like the real thing."""
    def _fake(req, timeout=None):
        calls.append(req)
        status, body = responses.pop(0)
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, 'err', {}, io.BytesIO(body))
        return FakeResponse(status, body)
    return _fake


def install(fn) -> None:
    gsheets_oauth.urllib.request.urlopen = fn


def restore() -> None:
    gsheets_oauth.urllib.request.urlopen = _REAL_URLOPEN


class env_only:
    """Sets exactly these env vars for the block, clearing any not given
    among the three GSHEETS_* ones, and restores whatever was there after."""
    KEYS = ('GSHEETS_CLIENT_ID', 'GSHEETS_CLIENT_SECRET', 'GSHEETS_REFRESH_TOKEN')

    def __init__(self, **kv):
        self.kv = kv

    def __enter__(self):
        self.old = {k: os.environ.get(k) for k in self.KEYS}
        for k in self.KEYS:
            os.environ.pop(k, None)
        for k, v in self.kv.items():
            os.environ[k] = v
        return self

    def __exit__(self, *exc):
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return False


TOKEN_OK = (200, json.dumps({'access_token': 'tok-123', 'expires_in': 3600}).encode())


# --------------------------------------------------------------------- tests

def test_token_request_shape():
    calls: list = []
    install(fake_urlopen(calls, [TOKEN_OK]))
    try:
        with env_only(GSHEETS_CLIENT_ID='cid', GSHEETS_CLIENT_SECRET='csecret', GSHEETS_REFRESH_TOKEN='rtok'):
            tok = gsheets_oauth.access_token(gsheets_oauth.creds())
    finally:
        restore()
    check('access token returned', tok, 'tok-123')
    check('exactly one HTTP call', len(calls), 1)
    req = calls[0]
    check('posts to the real token endpoint', req.full_url, gsheets_oauth.TOKEN_URL)
    check('method is POST', req.get_method(), 'POST')
    form = urllib.parse.parse_qs(req.data.decode())
    check('form carries client_id', form.get('client_id'), ['cid'])
    check('form carries client_secret', form.get('client_secret'), ['csecret'])
    check('form carries refresh_token', form.get('refresh_token'), ['rtok'])
    check('form carries grant_type', form.get('grant_type'), ['refresh_token'])


def test_get_output_byte_identical_to_reference_format():
    """`~/bin/gsheets get` does `json.dump(values, sys.stdout, indent=1)` then
    a bare `print()`. Ours must match exactly, since callers (`GsheetsCLI`)
    parse stdout with `json.loads`."""
    values = [['name', 'level'], ['Acme', '3'], ['Beta']]  # ragged on purpose
    calls: list = []
    install(fake_urlopen(calls, [TOKEN_OK, (200, json.dumps({'values': values}).encode())]))
    try:
        with env_only(GSHEETS_CLIENT_ID='cid', GSHEETS_CLIENT_SECRET='csecret', GSHEETS_REFRESH_TOKEN='rtok'):
            out = io.StringIO()
            with redirect_stdout(out):
                rc = gsheets_oauth.main(['get', 'SHEET1', "'Oct 2026'!A1:BM20"])
    finally:
        restore()
    expected = io.StringIO()
    json.dump(values, expected, indent=1)
    expected.write('\n')
    check('exit code 0', rc, 0)
    check('stdout matches reference byte-for-byte', out.getvalue(), expected.getvalue())
    check('parses back to the same rows', json.loads(out.getvalue()), values)
    get_req = calls[1]
    check('method is GET', get_req.get_method(), 'GET')
    check('auth header carries the token', get_req.get_header('Authorization'), 'Bearer tok-123')
    check('range is in the URL (percent-encoded)', 'A1%3ABM20' in get_req.full_url or 'A1:BM20' in get_req.full_url, True)


def test_update_body_and_value_input_option():
    calls: list = []
    install(fake_urlopen(calls, [TOKEN_OK, (200, json.dumps({'updatedCells': 4}).encode())]))
    try:
        with env_only(GSHEETS_CLIENT_ID='cid', GSHEETS_CLIENT_SECRET='csecret', GSHEETS_REFRESH_TOKEN='rtok'):
            out = io.StringIO()
            with redirect_stdout(out):
                rc = gsheets_oauth.main(['update', 'SHEET1', 'Sheet1!A1:B1', json.dumps([['x', 'y']])])
    finally:
        restore()
    check('exit code 0', rc, 0)
    check('stdout matches reference format', out.getvalue(), 'updated 4 cells\n')
    update_req = calls[1]
    check('method is PUT', update_req.get_method(), 'PUT')
    check('valueInputOption=USER_ENTERED on the URL', 'valueInputOption=USER_ENTERED' in update_req.full_url, True)
    check('auth header carries the token', update_req.get_header('Authorization'), 'Bearer tok-123')
    check('content-type is json', update_req.get_header('Content-type'), 'application/json')
    check('body is {"values": [...]}', json.loads(update_req.data.decode()), {'values': [['x', 'y']]})


def test_dry_run_never_calls_update_without_values_json():
    """Argument-shape guard, not a network test: `update` with too few args
    refuses before any HTTP call (and before any creds lookup)."""
    calls: list = []
    install(fake_urlopen(calls, []))
    try:
        err = io.StringIO()
        with redirect_stderr(err):
            rc = gsheets_oauth.main(['update', 'SHEET1', 'Sheet1!A1:B1'])
    finally:
        restore()
    check('refuses with exit 1', rc, 1)
    check('no HTTP calls made', len(calls), 0)
    check('usage message on stderr', 'usage' in err.getvalue(), True)


def test_error_path_prints_no_secret():
    """Worst case: the refresh token itself is a value that would be
    unmistakable if echoed. Even if the (fake) error body contains it in a
    field we don't surface, nothing printed may contain that value."""
    secret = 'rtok-SECRET-9f8e7d6c5b4a'
    err_body = json.dumps({
        'error': 'invalid_grant',
        'error_description': f'refresh token {secret} is invalid',
    }).encode()
    calls: list = []
    install(fake_urlopen(calls, [(400, err_body)]))
    try:
        with env_only(GSHEETS_CLIENT_ID='cid', GSHEETS_CLIENT_SECRET='csecret', GSHEETS_REFRESH_TOKEN=secret):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = gsheets_oauth.main(['get', 'SHEET1', 'Sheet1!A1:B2'])
    finally:
        restore()
    check('exit code 1 on auth failure', rc, 1)
    check('stdout is empty', out.getvalue(), '')
    check('stderr never contains the secret', secret in err.getvalue(), False)
    check('stderr still says something useful', 'invalid_grant' in err.getvalue(), True)


def test_missing_creds_message():
    calls: list = []
    install(fake_urlopen(calls, []))
    old_local = gsheets_oauth.LOCAL_TOKEN_FILE
    gsheets_oauth.LOCAL_TOKEN_FILE = '/nonexistent/does-not-exist/token.json'
    try:
        with env_only():  # all three GSHEETS_* vars cleared
            err = io.StringIO()
            with redirect_stderr(err):
                rc = gsheets_oauth.main(['get', 'SHEET1', 'Sheet1!A1:B2'])
    finally:
        gsheets_oauth.LOCAL_TOKEN_FILE = old_local
        restore()
    check('exit code 1', rc, 1)
    check('no HTTP calls made (fails before any request)', len(calls), 0)
    check('stderr names the missing-credentials case', 'no credentials' in err.getvalue(), True)


def test_local_token_file_fallback():
    """With no env vars, a local token file in the real shape (client_id,
    client_secret, refresh_token, token_uri) is used instead."""
    calls: list = []
    install(fake_urlopen(calls, [TOKEN_OK]))
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'crm-bot-token.json')
        with open(path, 'w') as f:
            json.dump({
                'client_id': 'local-cid', 'client_secret': 'local-secret',
                'refresh_token': 'local-rtok', 'token_uri': gsheets_oauth.TOKEN_URL,
            }, f)
        old_local = gsheets_oauth.LOCAL_TOKEN_FILE
        gsheets_oauth.LOCAL_TOKEN_FILE = path
        try:
            with env_only():
                c = gsheets_oauth.creds()
                tok = gsheets_oauth.access_token(c)
        finally:
            gsheets_oauth.LOCAL_TOKEN_FILE = old_local
            restore()
    check('falls back to the local file', c['client_id'], 'local-cid')
    check('token still comes back', tok, 'tok-123')
    form = urllib.parse.parse_qs(calls[0].data.decode())
    check('refresh call uses the local refresh_token', form.get('refresh_token'), ['local-rtok'])


def test_retries_429_then_succeeds():
    calls: list = []
    install(fake_urlopen(calls, [(429, b'{}'), TOKEN_OK]))
    orig_sleep = gsheets_oauth.time.sleep
    gsheets_oauth.time.sleep = lambda *_a, **_kw: None  # no real waiting in tests
    try:
        with env_only(GSHEETS_CLIENT_ID='cid', GSHEETS_CLIENT_SECRET='csecret', GSHEETS_REFRESH_TOKEN='rtok'):
            tok = gsheets_oauth.access_token(gsheets_oauth.creds())
    finally:
        gsheets_oauth.time.sleep = orig_sleep
        restore()
    check('retried past the 429 and got a token', tok, 'tok-123')
    check('two attempts made', len(calls), 2)


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_') and callable(v)]
    for t in tests:
        t()
    if FAILURES:
        print(f'{len(FAILURES)} failure(s):')
        for f in FAILURES:
            print(' -', f)
        return 1
    print(f'{len(tests)} tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
