"""
The Attio side of the finder: picking which accounts to run, loading what
Attio already knows about them, and writing back what a run learns.

Read-only use of `tools/ingest/attio.py` — that module is not touched, it
already has everything this needs (`query`, `referencing`, `merge`, the
`Attio.value` / `Attio.options` / `Attio.record_id` static helpers).

Every function here works against anything shaped like `Attio`
(`.query`, `.referencing`, `.merge`, `.dry_run`) — including the small
fixture-backed stand-in `run.py` builds under `--fixtures` and the one
`test_finder.py` builds for the `pick()` ordering tests — so none of it
does its own HTTP.
"""
from __future__ import annotations

from ..ingest.attio import Attio
from .models import Account, bare_domain, split_name

COMPANIES = 'companies'
PEOPLE = 'people'


def _account_domain(record: dict) -> str | None:
    for entry in (record.get('values') or {}).get('domains') or []:
        candidate = bare_domain(entry.get('domain') if isinstance(entry, dict) else None)
        if candidate:
            return candidate
    return None


def _account_from_record(record: dict) -> Account | None:
    """`None` when the record can't stand as a usable Account: no bare
    domain, or no company LinkedIn page (accounts.pick's step 2)."""
    domain = _account_domain(record)
    linkedin = Attio.value(record, 'linkedin')
    if not domain or not linkedin:
        return None
    return Account(
        record_id=Attio.record_id(record),
        name=Attio.value(record, 'name') or domain,
        domain=domain,
        linkedin=linkedin,
        employee_range=Attio.value(record, 'employee_range'),
        sub_niche=Attio.options(record, 'sub_niche'),
        sweep_state=Attio.value(record, 'sweep_state'),
        catch_all=Attio.value(record, 'catch_all'),
        email_convention=Attio.value(record, 'email_convention'),
    )


def pick(attio: Attio, n: int, *, niche: str = 'Property Management',
         sizes: tuple[str, ...] = ('11-50', '51-250')) -> list[Account]:
    """`n` ICP accounts, fewest free verified people first.

    Two reads only, both size-aware (`tools/ingest/CLAUDE.md`): the company
    query filtered server-side on niche and size, and ONE people query
    filtered server-side on `email_verification = Verified` to build the
    per-company count this sorts on. Never a query on `sweep_state` — nothing
    writes it yet, so a server-side filter there returns zero rows; the
    roster station stops Engaged/Cooling/Blocked accounts instead, using the
    `sweep_state` this still reads onto every Account.
    """
    companies = attio.query(COMPANIES, {
        '$and': [
            {'niche': niche},
            {'$or': [{'employee_range': size} for size in sizes]},
        ],
    })
    candidates: dict[str, Account] = {}
    for record in companies:
        account = _account_from_record(record)
        if account is not None:
            candidates[account.record_id] = account
    if not candidates:
        return []

    verified_people = attio.query(PEOPLE, {'email_verification': 'Verified'})
    count_by_company: dict[str, int] = {}
    for person in verified_people:
        for link in (person.get('values') or {}).get('company') or []:
            target = link.get('target_record_id')
            if target:
                count_by_company[target] = count_by_company.get(target, 0) + 1

    ordered = sorted(
        candidates.values(),
        key=lambda a: (count_by_company.get(a.record_id, 0), a.record_id),
    )
    return ordered[:n]


def one(attio: Attio, domain: str) -> Account | None:
    """The single account at `domain`, for `--account <domain>` runs."""
    target = bare_domain(domain)
    if not target:
        return None
    record = attio.resolve_by(COMPANIES, 'domains', target)
    if record is None:
        return None
    return _account_from_record(record)


def load_known_emails(attio: Attio, accounts: list[Account]) -> None:
    """Fills `Account.known_emails` in place with every VERIFIED person
    Attio already links to one of these accounts — the seed a domain's
    email convention is learned from. One batched `referencing` read
    (`tools/ingest/attio.py`'s own `_OR_BATCH` chunking), never a per-account
    query and never a walk of the whole people object.
    """
    by_id = {a.record_id: a for a in accounts}
    if not by_id:
        return
    people = attio.referencing(PEOPLE, 'company', list(by_id), target_object=COMPANIES)
    for person in people:
        if Attio.value(person, 'email_verification') != 'Verified':
            continue
        email = None
        for entry in (person.get('values') or {}).get('email_addresses') or []:
            if entry.get('email_address'):
                email = entry['email_address']
                break
        if not email:
            continue
        name_entries = (person.get('values') or {}).get('name') or []
        if not name_entries:
            continue
        first, last = split_name(name_entries[0].get('first_name'),
                                  name_entries[0].get('last_name'))
        if not first or not last:
            continue
        for link in (person.get('values') or {}).get('company') or []:
            account = by_id.get(link.get('target_record_id'))
            if account is not None:
                account.known_emails.append((first, last, email))


def write_company_facts(attio: Attio, account: Account, *, email_convention: str | None,
                        catch_all: str | None) -> dict:
    """Writes the learned email pattern and/or the catch-all probe result
    onto the company. No-op when `attio.dry_run` — the caller still gets
    back which fields it *would* have written, in `skipped`, so a dry run's
    report can show the same `attio_writes` shape a live one would."""
    values: dict[str, str] = {}
    if email_convention:
        values['email_convention'] = email_convention
    if catch_all:
        values['catch_all'] = catch_all
    if not values:
        return {'written': [], 'skipped': []}
    if attio.dry_run:
        return {'written': [], 'skipped': list(values)}
    attio.merge(COMPANIES, account.record_id, values)
    return {'written': list(values), 'skipped': []}
