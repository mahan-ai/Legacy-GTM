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
`load_facts`, `facts_for`, `write_facts`. `ACCOUNT_FACT_NAMES` is the one list
of facts researched BEFORE allocation; the planner keeps a copy of it, so the
name and the tuple stay exactly as they are.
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

# Facts derived from other facts, not read off a page: no source_url needed.
DERIVED_NAMES = frozenset({'listing_category'})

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


def facts_for(facts: list[dict], *, account_id: str, record_id: str | None = None,
              today: str) -> dict[str, str]:
    """Unexpired name -> value for one account, plus that person's own facts
    when `record_id` is given (person facts must match both ids, and win over
    an account fact of the same name). A fact with expires_at < today does
    not exist. If one name appears more than once (facts from several runs),
    the latest found_at wins."""
    day = parse_date(today, 'today').isoformat()
    chosen: dict[str, tuple[int, str, str]] = {}  # name -> (rank, found_at, value)
    for fact in facts:
        if fact.get('account_id') != account_id:
            continue
        if fact.get('expires_at', '') < day:
            continue
        if fact.get('scope') == 'account':
            rank = 0
        elif fact.get('scope') == 'person' and record_id and fact.get('record_id') == record_id:
            rank = 1
        else:
            continue
        cand = (rank, fact.get('found_at', ''), fact['value'])
        prev = chosen.get(fact['name'])
        if prev is None or cand[:2] >= prev[:2]:
            chosen[fact['name']] = cand
    return {name: v[2] for name, v in chosen.items()}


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
