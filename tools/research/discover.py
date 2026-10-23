"""
Node 2 (context/process/05-personalize.md): the six Exa query shapes per
person, collapsed from the 182 ad-hoc searches four hand-run batches
actually needed. Zero model tokens — this is a fixed recipe, not adaptive
research; the evidence pack it produces is what identify (a later unit)
judges for identity and artifact.
"""
from __future__ import annotations

import json
import os
import threading
from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor

from .exa import Exa, ExaCreditsExhausted, ExaError
from .state import Person, RunDir, stop_row
from ..ingest.ledger import Stage

# People searched at once (one person's own searches stay in shape order: the
# early stop reads each answer). 1 = one person at a time, the rule before
# 2026-10-16 and the off switch (or env RESEARCH_DISCOVER_THREADS=1). Only a
# client that declares `threadsafe` (exa.Exa does) is shared between threads.
DISCOVER_THREADS = 4

QUERY_SHAPES = ('name_company', 'interview', 'podcast', 'linkedin', 'news_award', 'nickname')

NICKNAMES: dict[str, str] = {
    'thomas': 'tom', 'jonathan': 'jon', 'kenneth': 'ken', 'robert': 'bob',
    'william': 'bill', 'richard': 'rick', 'michael': 'mike', 'christopher': 'chris',
    'katherine': 'kate', 'elizabeth': 'liz', 'joseph': 'joe', 'daniel': 'dan',
    'matthew': 'matt', 'nicholas': 'nick', 'benjamin': 'ben', 'samuel': 'sam',
    'andrew': 'andy', 'edward': 'ed', 'anthony': 'tony', 'patrick': 'pat',
    'gregory': 'greg', 'timothy': 'tim', 'charles': 'charlie', 'stephen': 'steve',
    'steven': 'steve', 'lawrence': 'larry',
}

# Exa's own cost sheet, applied per successful search (a skipped/offline or
# a failed search never bills). Kept here, not in exa.py, because cost is a
# fact about how this tool spends its budget, not about the client.
_COST_PER_SEARCH = 0.005


def nickname(name: str) -> str:
    """The common nickname for a first name, or the name unchanged (same
    case, whitespace stripped) when none is known."""
    first = (name or '').strip()
    mapped = NICKNAMES.get(first.lower())
    return mapped.capitalize() if mapped else first


def queries_for(p: Person) -> list[tuple[str, str]]:
    """Exactly six (shape, query) pairs in QUERY_SHAPES order. The nickname
    query is `('nickname', '')` — never sent — when the person's first name
    has no known nickname, since a name searched against itself twice is
    wasted budget."""
    anchor = p.company or p.domain
    name = p.name.strip()
    parts = name.split()
    first = parts[0] if parts else ''
    last = parts[-1] if len(parts) > 1 else ''

    out = [
        ('name_company', f'"{name}" {anchor}'.strip()),
        ('interview', f'"{name}" {anchor} interview'.strip()),
        ('podcast', f'"{name}" {anchor} podcast episode'.strip()),
        ('linkedin', f'"{name}" {anchor} site:linkedin.com'.strip()),
        ('news_award', f'"{name}" {p.city or anchor} award OR news'.strip()),
    ]

    nick = nickname(first) if first else ''
    if nick and nick != first:
        out.append(('nickname', f'"{nick} {last}" {anchor}'.strip()))
    else:
        out.append(('nickname', ''))

    return out


def _normalize_url(url: str) -> str:
    u = (url or '').strip().lower()
    if u.startswith('http://'):
        u = u[len('http://'):]
    elif u.startswith('https://'):
        u = u[len('https://'):]
    if u.startswith('www.'):
        u = u[4:]
    u = u.split('?', 1)[0]
    return u.rstrip('/')


def _own_domain_hit(p: Person, hits: list[dict]) -> bool:
    """True when one of this shape's hits sits on the person's own domain
    (or a subdomain of it) -- e.g. their company's press page or blog."""
    dom = (p.domain or '').strip().lower()
    if dom.startswith('www.'):
        dom = dom[4:]
    if not dom:
        return False
    for h in hits:
        host = _normalize_url(h.get('url') or '').split('/', 1)[0]
        if host and (host == dom or host.endswith('.' + dom)):
            return True
    return False


def _named_article_hit(p: Person, hits: list[dict]) -> bool:
    """True when one of this shape's hits has the person's own name in its
    title -- a named article about them, not just an incidental mention."""
    name = (p.name or '').strip().lower()
    if not name:
        return False
    for h in hits:
        if name in (h.get('title') or '').lower():
            return True
    return False


def _shape_has_strong_evidence(p: Person, hits: list[dict]) -> bool:
    """The early-stop rule's definition of 'enough evidence': a hit on the
    person's own domain, or a hit whose title names them directly. Two
    shapes clearing this bar is worth more than four more shapes of
    generic search noise -- see `discover`'s docstring."""
    return _own_domain_hit(p, hits) or _named_article_hit(p, hits)


def build_pack(p: Person, hits: dict[str, list[dict]], *, budget_chars: int = 12000,
               per_hit_chars: int = 1200) -> dict:
    """Pure. Dedupes hits by normalised URL (first shape to find a URL wins,
    in QUERY_SHAPES order), drops empty-text hits, ranks by (shape index,
    then -score), truncates each hit's text, then drops from the tail until
    the serialised pack fits `budget_chars` (~3k tokens). `searched` lists
    the queries that actually ran (a shape is a key of `hits` once it was
    searched, hits or not), so identify can tell its agent not to pay for
    them again (context/process/19-exa-cost-trim.md)."""
    seen_urls: set[str] = set()
    ranked: list[dict] = []
    shapes_with_hits: list[str] = []

    for shape_idx, shape in enumerate(QUERY_SHAPES):
        found_any = False
        for h in hits.get(shape) or []:
            text = (h.get('text') or '').strip()
            if not text:
                continue
            norm = _normalize_url(h.get('url') or '')
            if not norm or norm in seen_urls:
                continue
            seen_urls.add(norm)
            found_any = True
            ranked.append({
                '_rank': (shape_idx, -(h.get('score') or 0)),
                'title': h.get('title') or '',
                'url': h.get('url') or '',
                'publishedDate': h.get('publishedDate') or '',
                'author': h.get('author') or '',
                'text': text[:per_hit_chars],
                'score': h.get('score') or 0,
            })
        if found_any:
            shapes_with_hits.append(shape)

    ranked.sort(key=lambda h: h['_rank'])
    for h in ranked:
        del h['_rank']

    def _size(items: list[dict]) -> int:
        return len(json.dumps(items))

    while ranked and _size(ranked) > budget_chars:
        ranked.pop()

    return {
        'person': p.to_json(),
        'queries': [[shape, q] for shape, q in queries_for(p)],
        'searched': [[shape, q] for shape, q in queries_for(p) if shape in hits],
        'hits': ranked,
        'chars': _size(ranked),
        'shapes_with_hits': shapes_with_hits,
    }


_ADAPTED_CAP = 2
_ADAPTED_NUM_RESULTS = 2
_ADAPT_MIN_PEOPLE = 5


def discover(people: list[Person], exa: Exa, run: RunDir, stage: Stage, state: dict, *,
             max_searches_per_person: int = 3,
             exa_target_usd_per_person: float | None = 0.20,
             discover_threads: int | None = None) -> dict[str, dict]:
    """Runs the `discover` ledger stage: up to six queries per person, an
    evidence pack written to `run.pack_path(key)`, and the stops from
    context/process/05-personalize.md:

    - `queries_for` produced no non-empty query          -> discover:no_query
    - Exa refused a query for lack of credits             -> discover:credits_exhausted
      (detail = the vendor's own message, verbatim; the first time this
      happens, every remaining person in this call is stopped the same way
      without another call to Exa — a credits refusal never improves by
      hammering it again)
    - every query this person actually got to attempt     -> discover:api_error
      raised, none of them a credits refusal                (detail = str(e) of the last one)
    - the budget was already exhausted at the first query -> discover:budget_exhausted
    - every query ran but the pack has zero hits          -> discover:empty_pack
      (the key is also appended to `state['dig_list']`)

    A query that fails without exhausting every shape this person actually
    attempted is not a stop: the pack is built from whatever shapes did
    answer, and fewer than three answering shapes is flagged
    `discover:partial_shapes` rather than treated as a failure.

    `max_searches_per_person` (default 3, was 4 until 2026-09-15's Exa
    spend cut — decisions.md 21:13) caps how many of a person's up-to-six
    query shapes actually get sent to Exa, in `QUERY_SHAPES` priority
    order. Independent of the cap, and checked every iteration, is an
    early-stop rule: once two shapes have already turned up strong evidence
    — a hit on the person's own domain, or a hit whose title names them
    directly (`_shape_has_strong_evidence`) — no further shapes are
    searched for that person either. Enough evidence beats more evidence;
    both rules exist to cut Exa spend without losing the hits that
    actually produce good hooks. Every search that IS made is still
    costed exactly: `exa.last_cost` (Exa's own `costDollars.total` for that
    call) is used when the vendor returned it, falling back to the flat
    `_COST_PER_SEARCH` estimate only when it didn't.

    Adaptive downshift (decisions.md 2026-09-15 21:13): once at least
    `_ADAPT_MIN_PEOPLE` (5) people have been processed — any outcome, a
    stop before ever touching Exa counts too, since this tracks the
    running average `exa_usd` per person processed so far in the whole
    run — and that average tops `exa_target_usd_per_person` (default
    0.20, `None` disables the rule), every remaining person in this run
    is searched with `numResults=2` and a per-person cap of 2, regardless
    of what `max_searches_per_person`/the client's own configured
    `num_results` were. This is a one-way latch for the run: it never
    reverts even if the average later drops back under target, and it
    never raises the sample size above what was configured — only ever
    down to 2/2. `state['cost']['exa_adapted']` is always set (bool); when
    True, `exa_adapted_at_person` (the 1-based count of people processed
    when it kicked in), `exa_avg_usd_before_adapt` (the running average
    right before the switch) and `exa_avg_usd_after_adapt` (the run's
    final average per person, over every person `discover()` was given)
    are set too.

    Threads (2026-10-16): up to `discover_threads` people (default
    `DISCOVER_THREADS`, 4; env RESEARCH_DISCOVER_THREADS) are searched at
    once when the client is `threadsafe`, else one at a time. Only the Exa
    calls run on the threads: each person's result lands on this thread in
    input order (costs, the ledger, stop rows, pack files), so the outcome is
    the same as one at a time, with two bounded differences. A credits
    refusal stops every search not yet sent, but a person already in flight
    stops at its next search (and one that finished keeps its pack); and the
    downshift latch, read when a person is sent, reaches at most
    threads - 1 people later than one at a time would.
    """
    stage.arrive(people)
    packs: dict[str, dict] = {}
    # The first credits refusal any search saw; once set, no further search
    # is sent (never re-checked against the live API — a workspace does not
    # refill mid-run).
    refused: list[str] = []
    refused_lock = threading.Lock()
    adapt = {'on': False, 'at_person': None, 'avg_before': None}
    threads = _threads(discover_threads, exa)

    def _search(p: Person, queries: list[tuple[str, str]], cap: int, num_results: int | None) -> dict:
        """One person's Exa calls, in shape order, and nothing else: no
        state, ledger or file writes (those stay on the calling thread)."""
        r = {'hits': {}, 'costs': [], 'errors': 0, 'attempted': 0, 'budget_first': False,
             'last_error': '', 'credits': False}
        strong_shapes = 0
        for i, (shape, q) in enumerate(queries):
            if r['attempted'] >= cap:
                break  # per-person search cap reached
            if strong_shapes >= 2:
                break  # early-stop: enough evidence already, per the docstring
            if refused:
                # another person's search was refused for credits: never hammer it
                r['credits'], r['last_error'] = True, refused[0]
                break
            r['attempted'] += 1
            try:
                hits = exa.search(q, num_results=num_results)
                r['hits'][shape] = hits
                cost = getattr(exa, 'last_cost', None)
                r['costs'].append(_COST_PER_SEARCH if cost is None else cost)
                if _shape_has_strong_evidence(p, hits):
                    strong_shapes += 1
            except ExaCreditsExhausted as e:
                r['errors'] += 1
                r['last_error'], r['credits'] = str(e), True
                with refused_lock:
                    if not refused:
                        refused.append(str(e))
                break  # every remaining shape would fail the same vendor refusal
            except ExaError as e:
                r['errors'] += 1
                r['last_error'] = str(e)
                if i == 0 and 'budget exhausted' in str(e):
                    r['budget_first'] = True
        return r

    def _land(p: Person, queries: list[tuple[str, str]], r: dict | None, refused_detail: str | None) -> None:
        """One person's outcome, on this thread, in input order."""
        key = p.key
        if not queries:
            stage.stop(p, 'discover:no_query')
            stop_row(state, key, 'discover', 'discover:no_query')
            return

        if r is None:   # never searched: an earlier search was refused for credits
            stage.stop(p, 'discover:credits_exhausted', refused_detail)
            stop_row(state, key, 'discover', 'discover:credits_exhausted', refused_detail)
            return

        for cost in r['costs']:
            state['cost']['exa_searches'] = state['cost'].get('exa_searches', 0) + 1
            state['cost']['exa_usd'] = round(state['cost'].get('exa_usd', 0.0) + cost, 4)
            by_person = state['cost'].setdefault('exa_usd_by_person', {})
            by_person[key] = round(by_person.get(key, 0.0) + cost, 4)

        if r['credits']:
            stage.stop(p, 'discover:credits_exhausted', r['last_error'])
            stop_row(state, key, 'discover', 'discover:credits_exhausted', r['last_error'])
            return

        if r['budget_first']:
            stage.stop(p, 'discover:budget_exhausted')
            stop_row(state, key, 'discover', 'discover:budget_exhausted')
            return

        if r['attempted'] > 0 and r['errors'] == r['attempted']:
            stage.stop(p, 'discover:api_error', r['last_error'])
            stop_row(state, key, 'discover', 'discover:api_error', r['last_error'])
            return

        pack = build_pack(p, r['hits'])
        pack_path = run.pack_path(key)
        with open(pack_path, 'w') as f:
            f.write(json.dumps(pack, indent=1))
            f.write('\n')
        packs[key] = pack

        entry = state['people'].setdefault(key, {})
        entry['pack'] = os.path.relpath(pack_path, run.root)

        if not pack['hits']:
            state['dig_list'].append(key)
            stage.stop(p, 'discover:empty_pack')
            stop_row(state, key, 'discover', 'discover:empty_pack')
            return

        if len(pack['shapes_with_hits']) < 3:
            stage.flag(p, 'discover:partial_shapes')

        entry['status'] = 'researched'
        stage.pass_on(p)

    # In input order: (person, queries, the search (a Future on a thread, its
    # result inline) or None when never sent, the refusal that stopped it).
    window: deque = deque()
    landed = 0

    def _land_next() -> None:
        nonlocal landed
        p, queries, job, refused_detail = window.popleft()
        _land(p, queries, job.result() if isinstance(job, Future) else job, refused_detail)
        landed += 1
        if (not adapt['on'] and exa_target_usd_per_person is not None
                and landed >= _ADAPT_MIN_PEOPLE):
            avg = state['cost'].get('exa_usd', 0.0) / landed
            if avg > exa_target_usd_per_person:
                adapt['on'] = True
                adapt['at_person'] = landed
                adapt['avg_before'] = round(avg, 4)

    pool = ThreadPoolExecutor(max_workers=threads) if threads > 1 else None
    try:
        for p in people:
            queries = [(shape, q) for shape, q in queries_for(p) if q]
            cap = _ADAPTED_CAP if adapt['on'] else max_searches_per_person
            num_results = _ADAPTED_NUM_RESULTS if adapt['on'] else None
            if not queries or refused:
                window.append((p, queries, None, refused[0] if refused else None))
            elif pool is None:
                window.append((p, queries, _search(p, queries, cap, num_results), None))
            else:
                window.append((p, queries, pool.submit(_search, p, queries, cap, num_results), None))
            while len(window) >= threads:
                _land_next()
        while window:
            _land_next()
    finally:
        if pool is not None:
            pool.shutdown(wait=True)

    # `exa_searches` and `exa_usd` (total and per-person) are already exact,
    # accumulated call-by-call above using Exa's own reported cost where the
    # vendor provided it — recomputing a flat estimate here would silently
    # throw that away. See the docstring's cost paragraph.
    state['cost']['exa_adapted'] = adapt['on']
    if adapt['on']:
        state['cost']['exa_adapted_at_person'] = adapt['at_person']
        state['cost']['exa_avg_usd_before_adapt'] = adapt['avg_before']
        final_avg = state['cost'].get('exa_usd', 0.0) / len(people) if people else 0.0
        state['cost']['exa_avg_usd_after_adapt'] = round(final_avg, 4)

    return packs


def _threads(n: int | None, exa) -> int:
    """How many people discover searches at once: `n`, else the env
    override, else DISCOVER_THREADS; always 1 for a client that does not
    declare `threadsafe`."""
    if not getattr(exa, 'threadsafe', False):
        return 1
    if n is None:
        try:
            n = int(os.environ.get('RESEARCH_DISCOVER_THREADS') or DISCOVER_THREADS)
        except ValueError:
            n = DISCOVER_THREADS
    return max(1, n)
