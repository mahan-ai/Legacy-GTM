#!/usr/bin/env python3
"""EXPERIMENTAL: Exa web search and page fetch from the terminal, for research
agents on a Cursor cloud VM where the Exa MCP tools may not be configured. A
prompt that says "mcp__exa__web_search_exa" / "web_fetch_exa" means these.

    exa_cli.py search "Zillow 123 Main St Springfield IL rental" [--n 5] [--job listings]
    exa_cli.py fetch https://www.zillow.com/homes/... [--chars 6000] [--job openers]

Prints JSON: a list of {title, url, published, text}. The key comes from
EXA_API_KEY (environment or the repo's .env) and is never printed.

2026-10-23 cost trim (context/process/19-exa-cost-trim.md):
- `--n` stays at 5: a live check on 2026-10-23 showed Exa bills a flat
  $0.007 per search for 1, 3, 5 or 10 results, text included, so fewer
  results save nothing and only cost evidence.
- `--job` (listings / identify / openers / judge) is logged on every line,
  so a round's subagent spend can be split by job.
- A failed call is logged too (`status`, `error`), not just exited on.
- On a round VM the log goes to tools/research/runs/<D>-<L>-exa-calls.jsonl,
  which round.py's file list commits with the round; elsewhere it stays the
  daily exa-calls-<UTC date>.jsonl.
- The same search or fetch inside 24 h is answered from a machine-local
  cache (.cursor-round/exa-cache/, never committed) and logged as cached at
  $0. Off: EXA_CACHE=0 or --no-cache.
"""
import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
# Cost visibility for the Cursor subagents that run this from a bare terminal
# (listing research, identify, opener checks): until 2026-10-14 these calls
# were logged nowhere, so round_report.py's spend table was missing them
# entirely (context/research/cost-reduction-2026-10-14.md). One JSON line per
# call, append-only, never truncated.
LOG_DIR = os.path.join(ROOT, 'tools', 'research', 'runs')
CACHE_TTL_S = 24 * 3600


class ExaCallError(Exception):
    """A call that failed for good (after retries). `status` is the HTTP
    code, or 0 for a network error."""
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def key() -> str:
    k = os.environ.get('EXA_API_KEY')
    dot = os.path.join(ROOT, '.env')
    if not k and os.path.exists(dot):
        for line in open(dot):
            if line.startswith('EXA_API_KEY='):
                k = line.split('=', 1)[1].strip().strip('"').strip("'")
    if not k:
        sys.exit('exa_cli: EXA_API_KEY is not set')
    return k


def post(path: str, body: dict) -> dict:
    req = urllib.request.Request('https://api.exa.ai' + path, method='POST', data=json.dumps(body).encode(),
                                 headers={'x-api-key': key(), 'Content-Type': 'application/json',
                                          'User-Agent': 'gtm-hub-batch-cursor'})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read() or b'{}')
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** attempt)
                continue
            raise ExaCallError(e.code, f'exa_cli: {path} -> HTTP {e.code}: '
                                       f'{e.read()[:300].decode(errors="replace")}') from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(2 ** attempt)
                continue
            raise ExaCallError(0, f'exa_cli: {path} -> network error: {type(e).__name__}') from None
    return {}


def _cache_path(path: str, body: dict) -> str:
    digest = hashlib.sha256(json.dumps([path, body], sort_keys=True).encode()).hexdigest()[:32]
    return os.path.join(ROOT, '.cursor-round', 'exa-cache', f'{digest}.json')


def cached_post(path: str, body: dict, use_cache: bool) -> tuple[dict, bool]:
    """post(), unless the identical call was answered inside CACHE_TTL_S.
    Returns (doc, from_cache). Only a successful answer is cached; a cache
    that can't be read or written is skipped, never fatal."""
    cp = _cache_path(path, body)
    if use_cache:
        try:
            if time.time() - os.path.getmtime(cp) < CACHE_TTL_S:
                with open(cp) as f:
                    return json.load(f), True
        except (OSError, ValueError):
            pass
    doc = post(path, body)
    if use_cache and isinstance(doc, dict):
        try:
            os.makedirs(os.path.dirname(cp), exist_ok=True)
            with open(cp + '.tmp', 'w') as f:
                json.dump(doc, f)
            os.replace(cp + '.tmp', cp)
        except OSError:
            pass
    return doc, False


def hits(doc: dict, chars: int) -> list[dict]:
    return [{'title': h.get('title'), 'url': h.get('url'), 'published': h.get('publishedDate'),
             'text': (h.get('text') or '')[:chars]} for h in doc.get('results') or []]


def _round() -> tuple[str, str] | None:
    """(plan_date, label) of the round this checkout runs, from round.py's
    machine-local pointer (.cursor-round/current.json, or ROUND_POINTER).
    None off a round VM or when anything is unreadable."""
    try:
        ptr = os.environ.get('ROUND_POINTER') or os.path.join(ROOT, '.cursor-round', 'current.json')
        with open(ptr) as f:
            state = json.load(f).get('state')
        with open(state if os.path.isabs(state) else os.path.join(ROOT, state)) as f:
            rs = json.load(f)
        d, label = rs.get('plan_date'), rs.get('label')
        return (d, label) if isinstance(d, str) and isinstance(label, str) and d and label else None
    except (OSError, ValueError, AttributeError, TypeError):
        return None


def _tags(rnd: tuple[str, str] | None = None) -> dict:
    """BATCH_LABEL / ROUND_LABEL from the environment, only when the caller
    (round.py / batch.py) set one -- never invented, never required. On a
    round VM the pointer's label fills ROUND_LABEL when the env has none."""
    out = {}
    for k in ('BATCH_LABEL', 'ROUND_LABEL'):
        v = os.environ.get(k)
        if v:
            out[k] = v
    if rnd and 'ROUND_LABEL' not in out:
        out['ROUND_LABEL'] = rnd[1]
    return out


def log_call(kind: str, *, query: str | None = None, urls: list[str] | None = None,
              num_results: int = 0, results: int = 0, cost_dollars: dict | None = None,
              job: str | None = None, cached: bool = False, status: int | None = None,
              error: str | None = None) -> None:
    """Appends one JSONL line to LOG_DIR/exa-calls-<UTC date>.jsonl for this
    one call: ts, kind, query or urls (300 chars), num_results requested,
    results returned, Exa's own costDollars (None when the response didn't
    carry one). Append mode so a concurrent subagent never truncates
    another's lines; one write, flushed immediately. Never raises -- a
    logging failure must never break the search/fetch call itself -- and
    never writes the API key."""
    try:
        now = datetime.now(timezone.utc)
        row = {'ts': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'kind': kind,
               'num_results': num_results, 'results': results,
               'costDollars': cost_dollars if isinstance(cost_dollars, dict) else None}
        if query is not None:
            row['query'] = query[:300]
        if urls is not None:
            row['urls'] = ', '.join(urls)[:300]
        if job:
            row['job'] = job[:40]
        if cached:
            row['cached'] = True
        if status is not None:
            row['status'] = status
        if error:
            row['error'] = error[:300]
        rnd = _round()
        tags = _tags(rnd)
        if tags:
            row['tags'] = tags
        name = f'{rnd[0]}-{rnd[1]}-exa-calls.jsonl' if rnd else f"exa-calls-{now.strftime('%Y-%m-%d')}.jsonl"
        path = os.path.join(LOG_DIR, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'a') as f:
            f.write(json.dumps(row) + '\n')
            f.flush()
    except OSError:
        pass


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='Exa search / fetch')
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('search')
    s.add_argument('query')
    s.add_argument('--n', type=int, default=5)
    s.add_argument('--chars', type=int, default=1500)
    f = sub.add_parser('fetch')
    f.add_argument('urls', nargs='+')
    f.add_argument('--chars', type=int, default=6000)
    for p in (s, f):
        p.add_argument('--job', default=None, help='listings / identify / openers / judge (logged)')
        p.add_argument('--no-cache', action='store_true', help='always call Exa, never the 24 h cache')
    a = ap.parse_args(argv)
    use_cache = not a.no_cache and os.environ.get('EXA_CACHE', '1') != '0'
    if a.cmd == 'search':
        path, body = '/search', {'query': a.query, 'numResults': a.n, 'contents': {'text': {'maxCharacters': a.chars}}}
        what = {'query': a.query, 'num_results': a.n}
    else:
        path, body = '/contents', {'urls': a.urls, 'text': {'maxCharacters': a.chars}}
        what = {'urls': a.urls, 'num_results': len(a.urls)}
    try:
        doc, from_cache = cached_post(path, body, use_cache)
    except ExaCallError as e:
        log_call(a.cmd, job=a.job, status=e.status, error=str(e), **what)
        print(str(e), file=sys.stderr)
        return 1
    found = hits(doc, a.chars)
    cost = {'total': 0.0} if from_cache else (doc.get('costDollars') if isinstance(doc, dict) else None)
    log_call(a.cmd, results=len(found), cost_dollars=cost, job=a.job, cached=from_cache, **what)
    print(json.dumps(found, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
