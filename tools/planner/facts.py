"""
The R1 facts file, read as plain JSON
(`context/process/16-research-driven-allocation.md`, R1 and the R3
refinements agreed 2026-10-05).

`tools/research/runs/<date>-<label>-facts.json` is written and validated by
`tools/research`; the planner never imports that package. The FILE SHAPE is
the contract:

    {"run_id": "...", "generated_at": "...",
     "facts": [{"scope": "account", "account_id": "<attio id>", "domain": "...",
                "name": "listing_days", "value": "75", "found_at": "2026-10-05",
                "expires_at": "2026-10-07", ...}]}

A fact is valid while `as_of < expires_at`. `expires_at` is a date
(`YYYY-MM-DD`, read as 00:00 UTC that day) or an ISO datetime (a naive one
read as UTC). A fact past it does not exist. Account facts are keyed by
`account_id`, person facts (`scope: person`) by `record_id`. When one name
appears twice for the same subject (repeated `--facts`), the latest
`found_at` wins, then the later row (the later file).

An account's listing facts (`ACCOUNT_FACT_NAMES`) are ONE research result,
never mixed across files: they all come from the file whose
`listing_category` for that account wins by the rule above, and the
listing rows of every other file are `superseded`. Mixing runs would pair
one run's `listing_name` with another's `listing_days`, or keep an old
listing a newer `none` says is gone. When no file has an unexpired
`listing_category` for the account (R5 always writes one), its listing
rows are counted `no_category` and skipped: the account reads as not
researched.

A row the planner cannot read (no name, a blank value, no subject id, an
unreadable `expires_at`) is counted `unreadable` and skipped, never guessed.
A file that is missing, not JSON, or has no `facts` list raises
`ValueError`: a plan that silently read no facts would send every pick to
the end of its chain.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from .models import ACCOUNT_FACT_NAMES, LISTING_CATEGORY, Fact


def parse_expiry(text) -> datetime | None:
    """`'2026-10-07'` -> 2026-10-07 00:00 UTC; an ISO datetime -> itself
    (UTC when naive; a trailing `Z` accepted); anything else -> None."""
    if not isinstance(text, str) or not text.strip():
        return None
    text = text.strip()
    try:
        if len(text) == 10:
            d = date.fromisoformat(text)
            return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
        dt = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def as_of(today: date, now: datetime | None = None) -> datetime:
    """The instant facts are judged at: now, or 00:00 UTC on the plan's
    `--date` when that is later (a plan for a future day never counts a
    fact that expires before it starts). Never earlier than now: a past
    `--date` (a loop that crossed UTC midnight, a replay) still drops what
    has expired, as dispatch will at push."""
    now = now or datetime.now(timezone.utc)
    return max(now, datetime(today.year, today.month, today.day, tzinfo=timezone.utc))


@dataclass
class FactsIndex:
    account: dict[str, dict[str, Fact]] = field(default_factory=dict)   # account_id -> name -> Fact
    person: dict[str, dict[str, Fact]] = field(default_factory=dict)    # record_id -> name -> Fact
    summary: dict = field(default_factory=dict)


def _value(raw) -> str:
    if isinstance(raw, bool):
        return ''
    if isinstance(raw, (int, float)):
        return str(raw)
    return raw.strip() if isinstance(raw, str) else ''


def _read(path: str) -> list:
    try:
        with open(path) as f:
            doc = json.load(f)
    except OSError as e:
        raise ValueError(f'--facts {path}: cannot read ({e.strerror})') from None
    except json.JSONDecodeError as e:
        raise ValueError(f'--facts {path}: not JSON ({e})') from None
    facts = doc.get('facts') if isinstance(doc, dict) else None
    if not isinstance(facts, list):
        raise ValueError(f'--facts {path}: no "facts" list at the top level')
    return facts


def _keep(bucket: dict[str, Fact], name: str, fact: Fact) -> str:
    """The latest `found_at` wins, then the later row. Returns the count
    the row lands in."""
    prev = bucket.get(name)
    if prev is None or fact.found_at >= prev.found_at:
        bucket[name] = fact
    return 'kept' if prev is None else 'superseded'


def load(paths: list[str], when: datetime) -> FactsIndex:
    """Every unexpired fact in `paths` (in order), indexed by subject, an
    account's listing facts all from one file. `summary` counts what
    happened to each row: read = kept + superseded + expired + unreadable
    + no_category."""
    index = FactsIndex()
    counts = {'read': 0, 'kept': 0, 'superseded': 0, 'expired': 0, 'unreadable': 0,
              'no_category': 0}
    listing: dict[str, dict[int, dict[str, Fact]]] = {}   # account_id -> file number -> name -> Fact
    for file_no, path in enumerate(paths):
        for row in _read(path):
            counts['read'] += 1
            row = row if isinstance(row, dict) else {}
            scope, name, value = row.get('scope'), row.get('name'), _value(row.get('value'))
            subject = (row.get('account_id') if scope == 'account'
                       else row.get('record_id') if scope == 'person' else None)
            expires = parse_expiry(row.get('expires_at'))
            if not (isinstance(name, str) and name.strip() and value
                    and isinstance(subject, str) and subject and expires):
                counts['unreadable'] += 1
                continue
            if not when < expires:
                counts['expired'] += 1
                continue
            fact = Fact(value=value, expires_at=row['expires_at'].strip(), expires=expires,
                        found_at=str(row.get('found_at') or ''))
            name = name.strip()
            if scope == 'account' and name in ACCOUNT_FACT_NAMES:
                bucket = listing.setdefault(subject, {}).setdefault(file_no, {})
            else:
                bucket = (index.account if scope == 'account' else index.person).setdefault(subject, {})
            counts[_keep(bucket, name, fact)] += 1

    # One research result per account: the file whose listing_category wins.
    for account_id, by_file in listing.items():
        runs = [(f[LISTING_CATEGORY].found_at, n) for n, f in by_file.items() if LISTING_CATEGORY in f]
        winner = max(runs)[1] if runs else None
        for n, found in by_file.items():
            if n == winner:
                index.account.setdefault(account_id, {}).update(found)
                continue
            counts['kept'] -= len(found)
            counts['superseded' if winner is not None else 'no_category'] += len(found)
    index.summary = {'paths': list(paths), 'as_of': when.isoformat(), **counts,
                     'accounts': len(index.account), 'people': len(index.person)}
    return index
