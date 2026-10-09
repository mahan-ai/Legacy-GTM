"""
The team-page email hand-off: finder `find` -> ingest's people bank
(2026-10-08).

A firm's own team page sometimes prints a person's address next to their
name. `tools/finder/teampage.site_email` keeps it (own domain, verbatim,
never a shared inbox). Contract C1 fixes the people CSV's columns exactly,
with no email columns, so the address does not ride in the CSV: `find`
writes it beside the CSV as an R1-shaped facts file
(`context/process/16-research-driven-allocation.md`, the shape the
listing and presence facts use), `<date>-<label>-site-email-facts.json`:

    {"run_id": "...-site-email", "generated_at": "...", "kind": "site_email",
     "facts": [{"scope": "person", "account_id": "<attio company id>",
                "domain": "acme.com", "full_name": "Jane Doe",
                "linkedin": "https://www.linkedin.com/in/jane" | "",
                "name": "site_email", "value": "jane@acme.com",
                "source_url": "https://acme.com/team",
                "found_at": "2026-10-08", "expires_at": "2026-11-07"}]}

A person has no Attio record id yet when `find` runs, so a fact names its
person the way the C1 row does: the LinkedIn URL, else full name + company
domain. `run --source finder` reads the file next to the people CSV it is
given (same stem; no flag, so the loop's command line is unchanged) and
banks the address with `email_verification = Unknown`, never Verified: the
contact step verifies it with vulnv before any paid finder runs.
"""
from __future__ import annotations

import json
import os
from datetime import date, timedelta

from .normalize import clean_domain, clean_linkedin, clean_person_name, linkedin_match_key

FACT_NAME = 'site_email'
VALID_DAYS = 30
PEOPLE_SUFFIX = '-people.csv'
FACTS_SUFFIX = '-site-email-facts.json'
# What the address is banked as: on file, not yet verified. Not sendable
# (write.SENDABLE_VERIFICATION), so the queue refuses it and the planner
# still sends the person to the contact step.
PENDING_GRADE = 'Unknown'


def facts_path(people_csv: str) -> str:
    """The facts file that sits beside a finder people CSV."""
    if people_csv.endswith(PEOPLE_SUFFIX):
        return people_csv[:-len(PEOPLE_SUFFIX)] + FACTS_SUFFIX
    return os.path.splitext(people_csv)[0] + FACTS_SUFFIX


def facts_for(people, *, run_id: str, found_at: str) -> dict:
    """The facts document for `find`'s merged people (anything with
    `account`, `first_name`, `last_name`, `linkedin`, `email`,
    `email_page`): one fact per person whose team page printed an address."""
    expires = (date.fromisoformat(found_at) + timedelta(days=VALID_DAYS)).isoformat()
    facts = []
    for p in people:
        if not getattr(p, 'email', None):
            continue
        facts.append({
            'scope': 'person', 'account_id': p.account.record_id or '',
            'domain': p.account.domain,
            'full_name': f'{p.first_name} {p.last_name}'.strip(),
            'linkedin': p.linkedin or '', 'name': FACT_NAME, 'value': p.email,
            'source_url': getattr(p, 'email_page', None) or '',
            'found_at': found_at, 'expires_at': expires,
        })
    return {'run_id': run_id, 'generated_at': f'{found_at}T00:00:00Z', 'kind': FACT_NAME,
            'facts': facts}


def write(path: str, doc: dict) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or '.', exist_ok=True)
    with open(path, 'w') as f:
        json.dump(doc, f, indent=1)
    return path


def _name_key(name: str | None) -> str:
    return ' '.join((name or '').lower().split())


class SiteEmails:
    """The unexpired facts of one file, looked up by a normalised ingest
    row: its LinkedIn URL first, else its full name + company domain."""

    def __init__(self, facts: list[dict], today: str) -> None:
        self.by_linkedin: dict[str, str] = {}
        self.by_name: dict[tuple[str, str], str] = {}
        self.facts = 0
        self.expired = 0
        for fact in facts:
            if not isinstance(fact, dict) or fact.get('name') != FACT_NAME or not fact.get('value'):
                continue
            if str(fact.get('expires_at') or '9999') < today:
                self.expired += 1
                continue
            self.facts += 1
            email = str(fact['value']).strip().lower()
            linkedin = clean_linkedin(fact.get('linkedin') or None)
            if linkedin:
                self.by_linkedin[linkedin_match_key(linkedin)] = email
            name = clean_person_name(fact.get('full_name') or None)[0]
            domain = clean_domain(fact.get('domain') or None)
            if name and domain:
                self.by_name[(_name_key(name), domain)] = email

    def email_for(self, row) -> str | None:
        key = linkedin_match_key(getattr(row, 'linkedin', None))
        if key and key in self.by_linkedin:
            return self.by_linkedin[key]
        return self.by_name.get((_name_key(getattr(row, 'name', None)),
                                 getattr(row, 'company_domain', None) or ''))


def load_for(people_csv: str, today: str) -> SiteEmails | None:
    """The facts beside `people_csv`, or None when there is no such file.
    An unreadable file is no facts (the bank itself never depends on it)."""
    path = facts_path(people_csv)
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return SiteEmails([], today)
    return SiteEmails(doc.get('facts') or [] if isinstance(doc, dict) else [], today)


def attach(rows, people_csv: str, today: str) -> dict:
    """Sets `row.site_email` on every row a fact names. Returns the report
    block: facts read, expired, matched rows."""
    index = load_for(people_csv, today)
    if index is None:
        return {'file': None, 'facts': 0, 'expired': 0, 'matched': 0}
    matched = 0
    for row in rows:
        email = index.email_for(row)
        if email and not getattr(row, 'email', None):
            row.site_email = email
            matched += 1
    return {'file': os.path.basename(facts_path(people_csv)), 'facts': index.facts,
            'expired': index.expired, 'matched': matched}
