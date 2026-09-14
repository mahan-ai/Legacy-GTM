"""
Station 1 — Roster. One Apify run per account (`harvestapi~linkedin-company-
employees`, Short mode). The ledger unit here is the ACCOUNT: a run gets one
pass or one stop per company, never a per-person outcome — that is rank's
job, station 2 (`rank.py`).

See context/process/02-find-people.md and
context/research/people-finder-bakeoff-2026-09-10.md (E4) for the measured
numbers this station is built from.
"""
from __future__ import annotations

from .models import Account, Person, bare_domain, split_name

ROSTER_ACTOR = 'harvestapi~linkedin-company-employees'
_UNAVAILABLE_SWEEP_STATES = {'Engaged', 'Cooling', 'Blocked'}


def _urn(linkedin_url: str | None) -> str | None:
    """The last path segment of the roster's obfuscated profile URL
    (`.../in/ACwAA...`) — never a public slug at this station; that only
    exists after rank's resolve rung."""
    if not linkedin_url:
        return None
    return linkedin_url.rstrip('/').rsplit('/', 1)[-1] or None


def _title_and_company(item: dict) -> tuple[str | None, str | None]:
    """`currentPositions[0]` first. The flattened `title`/`company` keys are
    a post-processed research artifact
    (context/research/data/finder-bakeoff-2026-09-10/e4_apify_raw.json), kept
    only as a fallback so a differently-shaped fixture or a future actor
    version doesn't silently produce no titles at all. Never `headline` —
    freeform, maps badly, measured 2026-09-10."""
    positions = item.get('currentPositions') or []
    if positions:
        first = positions[0] or {}
        title, company = first.get('title'), first.get('companyName')
        if title or company:
            return title, company
    return item.get('title'), item.get('company')


def harvest(accounts: list[Account], stage, *, apify, cap: int = 50, budget) -> list[Person]:
    stage.arrive(accounts)
    people: list[Person] = []

    for account in accounts:
        if account.sweep_state in _UNAVAILABLE_SWEEP_STATES:
            stage.stop(account, 'roster:account_not_available', detail=account.sweep_state)
            continue
        if bare_domain(account.domain) is None:
            stage.stop(account, 'roster:no_domain')
            continue
        if not account.linkedin:
            stage.stop(account, 'roster:no_company_linkedin')
            continue
        if budget.would_exceed('roster_profile', cap):
            stage.stop(account, 'roster:budget_exceeded')
            continue

        run = apify.run_actor(ROSTER_ACTOR, {
            'companies': [account.linkedin],
            'maxItems': cap,
            'profileScraperMode': 'Short ($4 per 1k)',
        })
        budget.charge('roster_profile', n=len(run.items), usd=run.usd)

        if run.status != 'SUCCEEDED':
            detail = (run.error or '')[:200]
            stage.stop(account, 'roster:actor_failed',
                       detail=f'{run.status}: {detail}' if detail else run.status)
            continue
        if not run.items:
            stage.stop(account, 'roster:empty')
            continue

        seen_urns: dict[str, None] = {}
        dropped = 0
        account_people: list[Person] = []
        for item in run.items:
            urn = _urn(item.get('linkedinUrl'))
            if urn and urn in seen_urns:
                dropped += 1
                continue
            if urn:
                seen_urns[urn] = None
            title, roster_company = _title_and_company(item)
            first, last = split_name(item.get('firstName'), item.get('lastName'))
            location = (item.get('location') or {}).get('linkedinText')
            account_people.append(Person(
                account=account,
                first_name=first,
                last_name=last,
                job_title=title,
                urn=urn,
                location=location,
                roster_company=roster_company,
            ))

        if dropped:
            stage.flag(account, 'roster:duplicate_profile', detail=f'{dropped} dropped')
        if len(run.items) >= cap:
            stage.flag(account, 'roster:capped')

        stage.pass_on(account)
        people.extend(account_people)

    return people
