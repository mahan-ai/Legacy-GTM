"""
R1 · the facts file (context/process/16-research-driven-allocation.md).

`tools/research/runs/<date>-<label>-facts.json`, one per batch:

    {"run_id": "...", "generated_at": "2026-10-05T18:00:00Z",
     "facts": [{"scope": "account", "account_id": "<attio record id>",
                "domain": "texasbmg.com", "name": "listing_days", "value": "75",
                "source_url": "https://...", "found_at": "2026-10-05",
                "expires_at": "2026-10-07", "evidence": "..."}]}

The FILE SHAPE is the contract: the planner reads it as plain JSON and never
imports this module. So everything written goes through `validate_fact`
first, and `load_facts` runs the same check on the way back in.

The three functions the planner side mirrors (keep them small and stable):
`load_facts`, `facts_for` (plus `facts_for_files` for several files), `write_facts`. `ACCOUNT_FACT_NAMES` is the one list
of facts researched BEFORE allocation; the planner keeps a copy of it, so the
name and the tuple stay exactly as they are.

Hiring facts (hiring.py, sales hook x magnet 2026-10-26, CONTEXT §3.5):
`HIRING_FACT_NAMES` is the second one-set family. Like the listing set, the
winning `hiring_category` (latest found_at) decides, and title, board, city
and posted are only taken with that same found_at, so an email never pairs a
job title from one pass with a posted date from another. `hiring_category`
is derived (no source_url, most of all for `none`); the other hiring facts
carry the job post's URL. The planner keeps its own copy of the tuple
(`models.HIRING_FACT_NAMES`).
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta

from ..ingest.report import now_iso

# Researched before allocation (listings.py). The planner keeps a copy.
ACCOUNT_FACT_NAMES = ('listing_category', 'listing_name', 'listing_days')

SCOPES = ('account', 'person')

# Researched by hiring.py (one set, like the listing facts). The planner
# keeps a copy (`models.HIRING_FACT_NAMES`); hiring_posted never goes in copy.
HIRING_CATEGORY = 'hiring_category'
HIRING_FACT_NAMES = (HIRING_CATEGORY, 'hiring_title', 'hiring_board', 'hiring_city',
                     'hiring_posted')

# The one-set families: (category fact, every name in the set). Each set is
# taken whole from one research pass (`facts_for`, `facts_for_files`).
FACT_SETS = (('listing_category', ACCOUNT_FACT_NAMES), (HIRING_CATEGORY, HIRING_FACT_NAMES))
_SET_OF = {name: cat for cat, names in FACT_SETS for name in names}

# Facts derived from other facts, not read off a page: no source_url needed.
DERIVED_NAMES = frozenset({'listing_category', HIRING_CATEGORY})

# Listing facts expire 48 h after found_at (dates, so found_at + 2 days).
LISTING_TTL_DAYS = 2

_REQUIRED = ('scope', 'account_id', 'domain', 'name', 'value',
             'source_url', 'found_at', 'expires_at', 'evidence')
_ALLOWED = frozenset(_REQUIRED) | {'record_id'}
_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def parse_date(text, what: str = 'date') -> date:
    """YYYY-MM-DD -> date, or ValueError naming `what`."""
    if not isinstance(text, str) or not _DATE_RE.match(text):
        raise ValueError(f'{what} must be YYYY-MM-DD, got {text!r}')
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError(f'{what} is not a real date: {text!r}') from None


def expires_for(found_at: str, days: int = LISTING_TTL_DAYS) -> str:
    return (parse_date(found_at, 'found_at') + timedelta(days=days)).isoformat()


def _nonblank(v) -> bool:
    return isinstance(v, str) and v.strip() != ''


def validate_fact(fact, where: str = 'fact') -> None:
    """Raises ValueError naming `where` and the first thing wrong."""
    if not isinstance(fact, dict):
        raise ValueError(f'{where}: must be an object, got {type(fact).__name__}')
    missing = [k for k in _REQUIRED if k not in fact]
    if missing:
        raise ValueError(f'{where}: missing keys {missing}')
    extra = sorted(set(fact) - _ALLOWED)
    if extra:
        raise ValueError(f'{where}: unknown keys {extra}')
    if fact['scope'] not in SCOPES:
        raise ValueError(f"{where}: scope must be 'account' or 'person', got {fact['scope']!r}")
    for k in ('account_id', 'name', 'value'):
        if not _nonblank(fact[k]):
            raise ValueError(f'{where}: {k} must be a non-empty string, got {fact[k]!r}')
    for k in ('domain', 'source_url', 'evidence'):
        if not isinstance(fact[k], str):
            raise ValueError(f'{where}: {k} must be a string, got {fact[k]!r}')
    record_id = fact.get('record_id')
    if fact['scope'] == 'person' and not _nonblank(record_id):
        raise ValueError(f'{where}: a person fact needs a record_id')
    if fact['scope'] == 'account' and record_id not in (None, ''):
        raise ValueError(f'{where}: an account fact carries no record_id, got {record_id!r}')
    if fact['name'] not in DERIVED_NAMES:
        url = fact['source_url'].strip()
        if not url:
            raise ValueError(f"{where}: {fact['name']} needs a source_url (only derived facts may omit it)")
        if not url.startswith(('http://', 'https://')):
            raise ValueError(f'{where}: source_url must be http(s), got {url!r}')
    found = parse_date(fact['found_at'], f'{where}: found_at')
    expires = parse_date(fact['expires_at'], f'{where}: expires_at')
    if expires < found:
        raise ValueError(f'{where}: expires_at {expires} is before found_at {found}')


def _key(fact: dict) -> tuple:
    return (fact['scope'], fact['account_id'], fact.get('record_id') or '', fact['name'])


def validate_facts(facts, where: str = 'facts') -> None:
    """Every fact valid, and no fact named twice for the same subject (two
    values for one variable would make `facts_for` a coin toss)."""
    if not isinstance(facts, list):
        raise ValueError(f'{where}: must be a list, got {type(facts).__name__}')
    seen: dict[tuple, int] = {}
    for i, fact in enumerate(facts):
        validate_fact(fact, f'{where}[{i}]')
        k = _key(fact)
        if k in seen:
            raise ValueError(f'{where}[{i}]: duplicate of {where}[{seen[k]}] '
                             f'({fact["scope"]} {fact["account_id"]} {fact["name"]})')
        seen[k] = i


def load_facts(path: str) -> list[dict]:
    """Reads and validates one facts file; returns its `facts` list.
    Raises ValueError (with the path in the message) on any bad shape."""
    try:
        with open(path) as f:
            doc = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f'{path}: not JSON ({e})') from None
    if not isinstance(doc, dict):
        raise ValueError(f'{path}: top level must be an object')
    if not _nonblank(doc.get('run_id')):
        raise ValueError(f'{path}: run_id must be a non-empty string')
    if not isinstance(doc.get('generated_at'), str):
        raise ValueError(f'{path}: generated_at must be a string')
    if 'facts' not in doc:
        raise ValueError(f'{path}: missing facts')
    try:
        validate_facts(doc['facts'])
    except ValueError as e:
        raise ValueError(f'{path}: {e}') from None
    return doc['facts']


def _alive(fact: dict, day: str) -> bool:
    """Valid while today < expires_at (planner and dispatch use the same
    rule: a fact is dead from 00:00 UTC on its expires_at date)."""
    return fact.get('expires_at', '') > day


def facts_for(facts: list[dict], *, account_id: str, record_id: str | None = None,
              today: str) -> dict[str, str]:
    """Unexpired name -> value for one account, plus that person's own facts
    when `record_id` is given (person facts must match both ids, and win over
    an account fact of the same name). A fact is dead on and after its
    expires_at date.

    Listing facts (ACCOUNT_FACT_NAMES) are taken as ONE set: the winning
    listing_category (latest found_at) decides, and listing_name /
    listing_days are only taken with that same found_at, so an email never
    combines a listing from one research pass with days from another. The
    hiring facts (HIRING_FACT_NAMES) are one set the same way, decided by
    hiring_category. Pass one facts file here, or use `facts_for_files` for
    several. Other names: the latest found_at wins."""
    day = parse_date(today, 'today').isoformat()
    live = []
    for fact in facts:
        if fact.get('account_id') != account_id or not _alive(fact, day):
            continue
        if fact.get('scope') == 'account':
            rank = 0
        elif fact.get('scope') == 'person' and record_id and fact.get('record_id') == record_id:
            rank = 1
        else:
            continue
        live.append((rank, fact))
    set_found = {cat: max((f.get('found_at', '') for r, f in live if r == 0 and f['name'] == cat),
                          default=None)
                 for cat, _names in FACT_SETS}
    chosen: dict[str, tuple[int, str, str]] = {}  # name -> (rank, found_at, value)
    for rank, fact in live:
        name = fact['name']
        if rank == 0 and name in _SET_OF and fact.get('found_at') != set_found[_SET_OF[name]]:
            continue
        cand = (rank, fact.get('found_at', ''), fact['value'])
        prev = chosen.get(name)
        if prev is None or cand[:2] >= prev[:2]:
            chosen[name] = cand
    return {name: v[2] for name, v in chosen.items()}


def facts_for_files(paths: list[str], *, account_id: str, record_id: str | None = None,
                    today: str) -> dict[str, str]:
    """`facts_for` across several facts files without mixing runs: each
    one-set family (the listing set, the hiring set) comes from the single
    file whose unexpired category fact for this account has the latest
    found_at (ties: the later file in `paths`); every other fact is merged
    across files, latest found_at winning."""
    day = parse_date(today, 'today').isoformat()
    docs = [load_facts(p) for p in paths]
    out = facts_for([f for facts in docs for f in facts
                     if not (f.get('scope') == 'account' and f['name'] in _SET_OF)],
                    account_id=account_id, record_id=record_id, today=today)
    for cat, names in FACT_SETS:
        best, best_key = None, None
        for i, facts in enumerate(docs):
            for f in facts:
                if (f.get('account_id') == account_id and f.get('scope') == 'account'
                        and f['name'] == cat and _alive(f, day)):
                    key = (f.get('found_at', ''), i)
                    if best_key is None or key > best_key:
                        best, best_key = i, key
        if best is None:
            continue
        one_set = facts_for([f for f in docs[best]
                             if f.get('scope') == 'account' and f['name'] in names],
                            account_id=account_id, today=today)
        out = {**one_set, **{k: v for k, v in out.items() if k not in names}}
    return out


def write_facts(path: str, run_id: str, facts: list[dict]) -> str:
    """Validates, then writes the R1 file (replacing any earlier one for the
    same run: the latest ingest is the batch's truth). Atomic rename, so a
    reader never sees half a file. Returns the path."""
    if not _nonblank(run_id):
        raise ValueError('run_id must be a non-empty string')
    validate_facts(facts)
    doc = {'run_id': run_id, 'generated_at': now_iso(), 'facts': facts}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f'{path}.tmp'
    with open(tmp, 'w') as f:
        f.write(json.dumps(doc, indent=1))
        f.write('\n')
    os.replace(tmp, path)
    return path
