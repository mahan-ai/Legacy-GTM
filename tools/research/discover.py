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

from .exa import Exa, ExaCreditsExhausted, ExaError
from .state import Person, RunDir, stop_row
from ..ingest.ledger import Stage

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


def build_pack(p: Person, hits: dict[str, list[dict]], *, budget_chars: int = 12000,
               per_hit_chars: int = 1200) -> dict:
    """Pure. Dedupes hits by normalised URL (first shape to find a URL wins,
    in QUERY_SHAPES order), drops empty-text hits, ranks by (shape index,
    then -score), truncates each hit's text, then drops from the tail until
    the serialised pack fits `budget_chars` (~3k tokens)."""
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
        'hits': ranked,
        'chars': _size(ranked),
        'shapes_with_hits': shapes_with_hits,
    }


def discover(people: list[Person], exa: Exa, run: RunDir, stage: Stage, state: dict) -> dict[str, dict]:
    """Runs the `discover` ledger stage: the six queries per person, an
    evidence pack written to `run.pack_path(key)`, and the stops from
    context/process/05-personalize.md:

    - `queries_for` produced no non-empty query          -> discover:no_query
    - Exa refused a query for lack of credits             -> discover:credits_exhausted
      (detail = the vendor's own message, verbatim; the first time this
      happens, every remaining person in this call is stopped the same way
      without another call to Exa — a credits refusal never improves by
      hammering it again)
    - every one of this person's queries raised, none of  -> discover:api_error
      them a credits refusal                                (detail = str(e) of the last one)
    - the budget was already exhausted at the first query -> discover:budget_exhausted
    - every query ran but the pack has zero hits          -> discover:empty_pack
      (the key is also appended to `state['dig_list']`)

    A query that fails without exhausting every shape for that person is
    not a stop: the pack is built from whatever shapes did answer, and
    fewer than three answering shapes is flagged `discover:partial_shapes`
    rather than treated as a failure.
    """
    stage.arrive(people)
    packs: dict[str, dict] = {}
    # Set on the first ExaCreditsExhausted this call sees; once set, every
    # later person is stopped without touching Exa again (never re-checked
    # against the live API — a workspace does not refill mid-run).
    credits_detail: str | None = None

    for p in people:
        key = p.key
        queries = [(shape, q) for shape, q in queries_for(p) if q]
        if not queries:
            stage.stop(p, 'discover:no_query')
            stop_row(state, key, 'discover', 'discover:no_query')
            continue

        if credits_detail is not None:
            stage.stop(p, 'discover:credits_exhausted', credits_detail)
            stop_row(state, key, 'discover', 'discover:credits_exhausted', credits_detail)
            continue

        hits_by_shape: dict[str, list[dict]] = {}
        errors = 0
        budget_exhausted_first = False
        last_error_detail = ''
        hit_credits = False

        for i, (shape, q) in enumerate(queries):
            try:
                hits_by_shape[shape] = exa.search(q)
                state['cost']['exa_searches'] = state['cost'].get('exa_searches', 0) + 1
            except ExaCreditsExhausted as e:
                errors += 1
                last_error_detail = str(e)
                hit_credits = True
                break  # every remaining shape would fail the same vendor refusal
            except ExaError as e:
                errors += 1
                last_error_detail = str(e)
                if i == 0 and 'budget exhausted' in str(e):
                    budget_exhausted_first = True

        if hit_credits:
            credits_detail = last_error_detail  # short-circuits every later person too
            stage.stop(p, 'discover:credits_exhausted', last_error_detail)
            stop_row(state, key, 'discover', 'discover:credits_exhausted', last_error_detail)
            continue

        if budget_exhausted_first:
            stage.stop(p, 'discover:budget_exhausted')
            stop_row(state, key, 'discover', 'discover:budget_exhausted')
            continue

        if errors == len(queries):
            stage.stop(p, 'discover:api_error', last_error_detail)
            stop_row(state, key, 'discover', 'discover:api_error', last_error_detail)
            continue

        pack = build_pack(p, hits_by_shape)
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
            continue

        if len(pack['shapes_with_hits']) < 3:
            stage.flag(p, 'discover:partial_shapes')

        entry['status'] = 'researched'
        stage.pass_on(p)

    state['cost']['exa_usd'] = round(state['cost'].get('exa_searches', 0) * _COST_PER_SEARCH, 4)
    return packs
