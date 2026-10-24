"""
Code-failure reporting to Better Stack (Luka, 2026-10-19).

Two kinds of failure land in Better Stack's error tracker, which alerts
#bugs and keeps 90 days of history Claude can read through the
`betterstack` MCP:

1. Code that throws. `run(main)` wraps a CLI's main(); `report(exc)` is for
   handlers that catch and carry on (Lambdas, CrashGuard).
2. Code that "succeeds" but did the wrong thing. `problem("...", **ctx)` for
   the silent failures our bug sweeps keep finding (a paid vendor returned
   zero, a batch sent nothing). Same message = same issue in Better Stack,
   so keep the message fixed and put the numbers in ctx.

Stdlib only, like the Lambda zip: it speaks the Sentry envelope protocol,
which Better Stack accepts, so moving to Sentry later is a DSN swap. It is a
no-op without BETTERSTACK_DSN_PY and never raises: reporting must not be the
thing that breaks a run.
"""
from __future__ import annotations

import json
import linecache
import os
import socket
import sys
import traceback
import urllib.request
import uuid
from datetime import datetime, timezone

DSN_ENV = 'BETTERSTACK_DSN_PY'
TIMEOUT_S = 3


def _environment() -> str:
    fn = os.environ.get('AWS_LAMBDA_FUNCTION_NAME', '')
    if fn:
        return 'dev' if fn.endswith('-dev') else 'prod'
    return os.environ.get('OBSERVE_ENV', 'local')


def _frames(tb) -> list[dict]:
    frames = []
    for frame, lineno in traceback.walk_tb(tb):
        path = frame.f_code.co_filename
        lines = [linecache.getline(path, n).rstrip('\n') for n in range(lineno - 3, lineno + 4)]
        frames.append({
            'filename': path.split('/tools/', 1)[-1] if '/tools/' in path else path,
            'abs_path': path,
            'function': frame.f_code.co_name,
            'module': frame.f_globals.get('__name__'),
            'lineno': lineno,
            'pre_context': lines[:3],
            'context_line': lines[3],
            'post_context': lines[4:],
            'in_app': '/tools/' in path,
        })
    return frames


def _exception(exc: BaseException) -> dict:
    chain = []
    while exc is not None and len(chain) < 5:
        chain.append({'type': type(exc).__name__, 'value': str(exc)[:2000],
                      'module': type(exc).__module__,
                      'stacktrace': {'frames': _frames(exc.__traceback__)}})
        exc = exc.__cause__ or exc.__context__
    return {'values': list(reversed(chain))}  # Sentry wants the root cause first


def _under_test() -> bool:
    """Test suites and selftests break things on purpose; never page #bugs."""
    argv0 = os.path.basename(sys.argv[0]) if sys.argv else ''
    return (argv0.startswith('test_') or 'pytest' in sys.modules
            or '--selftest' in sys.argv or os.environ.get('OBSERVE_OFF') == '1')


def _send(event: dict) -> str | None:
    dsn = os.environ.get(DSN_ENV, '').strip()
    if not dsn or _under_test():
        return None
    try:
        scheme, rest = dsn.split('://', 1)
        key, rest = rest.split('@', 1)
        host, project = rest.rsplit('/', 1)
        header = json.dumps({'event_id': event['event_id'], 'dsn': dsn, 'sent_at': event['timestamp']})
        body = '\n'.join([header, json.dumps({'type': 'event'}), json.dumps(event, default=str)])
        req = urllib.request.Request(
            f'{scheme}://{host}/api/{project}/envelope/', data=body.encode(), method='POST',
            headers={'Content-Type': 'application/x-sentry-envelope',
                     'X-Sentry-Auth': f'Sentry sentry_version=7, sentry_client=gtm-observe/1.0, sentry_key={key}'})
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return event['event_id'] if resp.status < 300 else None
    except Exception as error:  # never let reporting break the run
        print(f'observe: report not sent ({type(error).__name__})', file=sys.stderr)
        return None


def _event(level: str, tool: str | None, ctx: dict) -> dict:
    return {
        'event_id': uuid.uuid4().hex,
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'platform': 'python',
        'level': level,
        'environment': _environment(),
        'server_name': os.environ.get('AWS_LAMBDA_FUNCTION_NAME') or socket.gethostname(),
        'tags': {'tool': tool or 'unknown'},
        'extra': {k: v for k, v in ctx.items()},
    }


def report(exc: BaseException, tool: str | None = None, **ctx) -> str | None:
    """Send a caught exception. Returns the event id, or None if not sent."""
    event = _event('error', tool, ctx)
    event['exception'] = _exception(exc)
    return _send(event)


def problem(message: str, tool: str | None = None, level: str = 'warning', **ctx) -> str | None:
    """Send a silent failure: nothing threw, but the result is wrong.

    Keep `message` fixed ("finder: paid vendor returned zero") and put the
    details in ctx, so repeats group into one issue instead of many.
    """
    event = _event(level, tool, ctx)
    event['message'] = {'formatted': message}
    event['fingerprint'] = [tool or 'unknown', message]
    return _send(event)


def run(main, *args, tool: str | None = None) -> int:
    """`sys.exit(observe.run(main))`: report an uncaught crash, then re-raise it."""
    tool = tool or (main.__module__ or '').replace('tools.', '').replace('.__main__', '')
    try:
        return main(*args)
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as exc:
        report(exc, tool=tool, argv=' '.join(sys.argv[1:])[:500])
        raise
