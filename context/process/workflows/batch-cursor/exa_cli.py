#!/usr/bin/env python3
"""EXPERIMENTAL: Exa web search and page fetch from the terminal, for research
agents on a Cursor cloud VM where the Exa MCP tools may not be configured. A
prompt that says "mcp__exa__web_search_exa" / "web_fetch_exa" means these.

    exa_cli.py search "Zillow 123 Main St Springfield IL rental" [--n 5]
    exa_cli.py fetch https://www.zillow.com/homes/... [--chars 6000]

Prints JSON: a list of {title, url, published, text}. The key comes from
EXA_API_KEY (environment or the repo's .env) and is never printed.
"""
import argparse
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
            sys.exit(f'exa_cli: {path} -> HTTP {e.code}: {e.read()[:300].decode(errors="replace")}')
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < 3:
                time.sleep(2 ** attempt)
                continue
            sys.exit(f'exa_cli: {path} -> network error: {type(e).__name__}')
    return {}


def hits(doc: dict, chars: int) -> list[dict]:
    return [{'title': h.get('title'), 'url': h.get('url'), 'published': h.get('publishedDate'),
             'text': (h.get('text') or '')[:chars]} for h in doc.get('results') or []]


def _tags() -> dict:
    """BATCH_LABEL / ROUND_LABEL from the environment, only when the caller
    (round.py / batch.py) set one -- never invented, never required."""
    out = {}
    for k in ('BATCH_LABEL', 'ROUND_LABEL'):
        v = os.environ.get(k)
        if v:
            out[k] = v
    return out


def log_call(kind: str, *, query: str | None = None, urls: list[str] | None = None,
              num_results: int = 0, results: int = 0, cost_dollars: dict | None = None) -> None:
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
        tags = _tags()
        if tags:
            row['tags'] = tags
        path = os.path.join(LOG_DIR, f"exa-calls-{now.strftime('%Y-%m-%d')}.jsonl")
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
    a = ap.parse_args(argv)
    if a.cmd == 'search':
        doc = post('/search', {'query': a.query, 'numResults': a.n, 'contents': {'text': {'maxCharacters': a.chars}}})
        found = hits(doc, a.chars)
        log_call('search', query=a.query, num_results=a.n, results=len(found),
                 cost_dollars=doc.get('costDollars') if isinstance(doc, dict) else None)
    else:
        doc = post('/contents', {'urls': a.urls, 'text': {'maxCharacters': a.chars}})
        found = hits(doc, a.chars)
        log_call('fetch', urls=a.urls, num_results=len(a.urls), results=len(found),
                 cost_dollars=doc.get('costDollars') if isinstance(doc, dict) else None)
    print(json.dumps(found, indent=1))
    return 0


if __name__ == '__main__':
    sys.exit(main())
