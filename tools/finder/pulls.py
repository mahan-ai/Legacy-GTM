"""
The LinkedIn people source of the find path: four persona pulls per account
on `harvestapi~linkedin-company-employees`, each a filter tuned on 2026-10-05
(`runs/2026-10-05-persona-filter-runs.json`, `recommended`):

    E  seniority CXO + Owner/Partner           -> executives
    L  title "Leasing"                         -> leasing heads, managers, agents
    O  seniority VP + Director AND "Operations" -> heads of operations
    X  owner titles, CXO/Owner seniority out   -> owners the seniority tag misses

One run per company per pull, all launched at once (50 concurrent proven on
10-05); the four together cost about $0.14 an account against the old
one-roster run that missed most executives. The ledger unit is the pull row
`pull:<domain>:<key>`: four per account, each one pass or one stop. People
are not judged here; labelling decides who is a target.

Workers only call Apify. Every ledger write and every budget charge happens
in the main thread, in (account, pull) order, so a report is the same
whatever order the runs finished in.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from .budget import Budget
from .models import Account, ApifyRun, SourceRecord, linkedin_profile_url, split_name

PULL_KEYS = ('E', 'L', 'A', 'O', 'X')

_COMPANY_SLUG = re.compile(r'/company/([^/?#]+)', re.IGNORECASE)
_NAME_NOISE = frozenset({'llc', 'inc', 'corp', 'co', 'ltd', 'lp', 'llp', 'the', 'company'})


def pull_row_id(account: Account, pull: str, suffix: str = '') -> str:
    """`pull:<domain>:<key>`; a repair's second set carries suffix ':r'."""
    return f'pull:{account.domain}:{pull}{suffix}'


def pull_input(account: Account, pull: str, config: dict) -> dict:
    """The actor input: the company URL as stored (keeps www.), the shared
    settings, then the persona filter. Both maxItems and maxItemsPerCompany
    are set because the actor honours only one of them per batch mode
    (10-05 gotcha)."""
    pulls = config['persona_pulls']
    return {'companies': [account.linkedin], **pulls['common'], **pulls['pulls'][pull]}


def pull_key_for_input(input: dict, config: dict) -> str | None:
    """Which pull an actor input belongs to, for fixtures and tests: the
    most specific filter whose keys are all present with equal values."""
    pulls = config['persona_pulls']['pulls']
    matches = [key for key in PULL_KEYS
               if key in pulls and all(k in input and input[k] == v for k, v in pulls[key].items())]
    if not matches:
        return None
    return max(matches, key=lambda key: len(pulls[key]))


def _slug(url: str | None) -> str | None:
    match = _COMPANY_SLUG.search(url or '')
    return match.group(1).strip().casefold() if match else None


def _company_tokens(name: str | None) -> str:
    tokens = re.findall(r'[a-z0-9]+', (name or '').casefold())
    return ' '.join(t for t in tokens if t not in _NAME_NOISE)


def _choose_position(account: Account, positions: list[dict]) -> tuple[dict, bool]:
    """The current position at the account, when the profile has one: by
    company LinkedIn slug first, then by normalised company name. Otherwise
    the first position, marked as another company, so labelling can ask
    whether this person really works here."""
    account_slug = _slug(account.linkedin)
    if account_slug:
        for position in positions:
            slug = _slug(position.get('companyLinkedinUrl')) or _slug(position.get('companyUrl'))
            universal = (position.get('companyUniversalName') or '').strip().casefold()
            if slug == account_slug or universal == account_slug:
                return position, True
    account_name = _company_tokens(account.name)
    if account_name:
        for position in positions:
            if _company_tokens(position.get('companyName')) == account_name:
                return position, True
    return positions[0], False


def parse_item(account: Account, item: dict, pull: str, seq: int) -> SourceRecord:
    """One actor item -> one SourceRecord. Items with no name still become
    records; labelling stops them with a reason instead of losing them."""
    first, last = split_name(item.get('firstName'), item.get('lastName'))
    linkedin, urn = linkedin_profile_url(item.get('linkedinUrl'), item.get('publicIdentifier'))
    positions = [p for p in (item.get('currentPositions') or []) if isinstance(p, dict)]
    current = True
    if positions:
        position, company_match = _choose_position(account, positions)
        job_title = position.get('title') or None
        profile_company = position.get('companyName') or None
    elif item.get('title'):
        job_title, profile_company, company_match = item.get('title'), item.get('company'), None
    else:
        job_title, profile_company, company_match, current = None, None, None, False
    return SourceRecord(
        account=account, source='linkedin', first_name=first, last_name=last,
        job_title=job_title, linkedin=linkedin, urn=urn, profile_company=profile_company,
        company_match=company_match, current=current, pulls=[pull], seq=seq)


def run_pulls(accounts: list[Account], stage, *, apify, config: dict, budget: Budget,
              suffix: str = '') -> tuple[list[SourceRecord], dict[str, dict[str, str]]]:
    """Run the four persona pulls for every account. Returns the records in
    (account, pull, item) order and {domain: {pull: 'passed' | stop code}},
    which the result stage reads to decide whether an account was fully
    searched. `suffix` ':r' ledgers a repair's second set of pulls on the
    same stage (`find._repair_step`)."""
    pulls_cfg = config['persona_pulls']
    unit = config['unit_cost_usd']
    actor = pulls_cfg['actor']
    rows = [(account, key) for account in accounts for key in PULL_KEYS]
    stage.arrive([pull_row_id(a, k, suffix) for a, k in rows])
    status: dict[str, dict[str, str]] = {a.domain: {} for a in accounts}

    def stop(account: Account, key: str, reason: str, detail: str = '') -> None:
        stage.stop(pull_row_id(account, key, suffix), reason, detail=detail)
        status[account.domain][key] = reason

    scheduled: list[tuple[Account, str, dict]] = []
    reserved = 0.0
    for account, key in rows:
        if not account.linkedin:
            stop(account, key, 'linkedin:no_company_linkedin')
            continue
        if apify is None:
            stop(account, key, 'linkedin:actor_failed', 'APIFY_TOKEN not set')
            continue
        est = pulls_cfg['expected_profiles'][key] * unit['persona_profile'] + unit['persona_pull_run']
        if budget.spent_usd + reserved + est > budget.cap_usd:
            stop(account, key, 'linkedin:budget_exceeded', f'est ${est:.3f}')
            continue
        reserved += est
        scheduled.append((account, key, pull_input(account, key, config)))

    def launch(payload: dict) -> ApifyRun:
        return apify.run_actor(actor, payload, timeout_s=pulls_cfg['timeout_s'])

    results: list[ApifyRun] = []
    if scheduled:
        workers = max(1, min(pulls_cfg['max_concurrent'], len(scheduled)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(launch, payload) for _, _, payload in scheduled]
            for future in futures:
                try:
                    results.append(future.result())
                except Exception as error:  # a transport failure is a failed run, not a crash
                    results.append(ApifyRun(actor=actor, status='ERROR', items=[], usd=0.0,
                                            error=str(error)[:200]))

    records: list[SourceRecord] = []
    by_id: dict[str, dict[str, SourceRecord]] = {a.domain: {} for a in accounts}
    seq: dict[str, int] = {a.domain: 0 for a in accounts}
    for (account, key, payload), run in zip(scheduled, results):
        items = [i for i in (run.items or []) if isinstance(i, dict)]
        floor = len(items) * unit['persona_profile'] + unit['persona_pull_run']
        budget.charge('persona_profile', usd=max(run.usd or 0.0, floor))
        if run.status != 'SUCCEEDED':
            stop(account, key, 'linkedin:actor_failed', f'{run.status}: {(run.error or "")[:200]}')
            continue
        if not items:
            stop(account, key, 'linkedin:empty')
            continue
        row = pull_row_id(account, key, suffix)
        if len(items) >= payload.get('maxItemsPerCompany', 0):
            stage.flag(row, 'linkedin:capped', detail=f'{len(items)} items')
        seen = by_id[account.domain]
        repeats = 0
        for item in items:
            record = parse_item(account, item, key, seq[account.domain])
            seq[account.domain] += 1
            existing = seen.get(record.ledger_id)
            if existing is not None:
                if key not in existing.pulls:
                    existing.pulls.append(key)
                repeats += 1
                continue
            seen[record.ledger_id] = record
            records.append(record)
        if repeats:
            stage.flag(row, 'linkedin:duplicate_profile',
                       detail=f'{repeats} already returned by an earlier pull')
        stage.pass_on(row)
        status[account.domain][key] = 'passed'
    return records, status
