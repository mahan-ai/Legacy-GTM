"""
tools/finder/treg_people.py — the `linkedin` station's people source on treg.

`find --source treg` swaps the four Apify persona pulls (`pulls.run_pulls`)
for this module and changes nothing else: the identity station, the team
pages, persona labelling, merge and the result station run as they always
do. Same contract as `pulls.run_pulls`: `(records, {domain: {pull key:
'passed' | stop code}})`, the same `pull:<domain>:<key>` ledger rows, the
same stop codes (`linkedin:empty`, `linkedin:actor_failed`, ...).

Per account (accounts in parallel, vendors in parallel inside an account):

1. **Company.** `harvestapi.linkedin.company.profile` on the Attio company
   page ($0.004): the exact LinkedIn company name (Icypeas matches on it;
   its website filter returned 0 in the 2026-10-13 hand test) and the
   site LinkedIn has on file.
2. **Tier 1, every source at once**, all asked for the same union of target
   titles (`config['treg_people']['titles']`, built from the persona pulls):
   HarvestAPI lead search (LinkedIn), Icypeas, Hunter domain search,
   QuickEnrich domain search, LeadMagic employee finder, Dropleads,
   LeadsForge, Prospeo search (+ Crustdata / Lusha when configured).
3. **Tier 2, gap fill.** A target level (L4, L3, L2) no tier-1 row covers
   (by the persona rules alone) gets one Findymail employee search with that
   level's titles.

Rows from every vendor become `TregRecord`s: a row with a LinkedIn URL is a
`linkedin` record (merged across vendors on the profile), a row without one
is a `website`-shaped record that merge joins to the same person's profile
by name. A vendor's unmasked email rides on the record like a team-page
address: ingest banks it Unknown and `contact` verifies it before paying
anyone (pending-on-file). Rows whose title the rules already rule out
(`label:not_target` and the like) are dropped here and counted, never sent
to the label station; titles the rules can't read still go to the model.

Searches are limited per vendor (page sizes in config), everything returned
is kept: Luka 2026-10-12, "bank everyone found, searches are just limited".
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .budget import Budget
from .models import (Account, SourceRecord, bare_domain, linkedin_profile_url, match_name_key,
                     name_key, split_name)
from .persona import level_for, persona_for_title
from .pulls import LEGACY_KEYS, parse_item, pull_row_id

# treg answers the five persona rows of 2026-10-12 whatever
# `persona_pulls.active` says: its persona-to-row map (_KEY_FOR_PERSONA) is
# built on them. `find._pull_keys` reads this for a `--source treg` run.
TREG_KEYS = LEGACY_KEYS

# Persona -> the pull key its people would have come back under.
_KEY_FOR_PERSONA = {
    'C-suite': 'X', 'Head of operations': 'O', 'Head of leasing': 'L',
    'Leasing manager': 'L', 'Leasing agent': 'A',
}
_KEEP_REASONS = ('unknown', 'needs_company_check')
_SLUG = re.compile(r'[^a-z0-9]+')


@dataclass
class TregRecord(SourceRecord):
    """A `SourceRecord` that remembers every treg vendor that returned it."""
    vendors: list[str] = field(default_factory=list)
    email_confidence: float | None = None
    extra: dict = field(default_factory=dict)

    @property
    def ledger_id(self) -> str:
        if self.source == 'linkedin':
            return SourceRecord.ledger_id.fget(self)
        tail = _SLUG.sub('-', self.key.lower()).strip('-') or f'noname-{self.seq}'
        return f'tw:{self.account.domain}:{tail}'


# ------------------------------------------------------------------ helpers


def _domain_of(value: str | None) -> str | None:
    return bare_domain(value) if value else None


def _email_domain(email: str | None) -> str | None:
    return email.rsplit('@', 1)[1].lower() if email and '@' in email else None


def _usable_email(email: str | None, domain: str) -> str | None:
    """A vendor's address, only when it is a real one at the account (masked
    previews like `j***@x.com` and off-domain addresses are never kept)."""
    if not email or '*' in email or '@' not in email:
        return None
    return email.strip().lower() if _email_domain(email) == domain else None


def _match(account: Account, *, website: str | None = None, name: str | None = None) -> bool | None:
    """Does a vendor's own company field name this account? None = it didn't say."""
    host = _domain_of(website)
    if host:
        return host == account.domain
    return None


def _row(vendor: str, account: Account, *, first, last, title, linkedin=None,
         public_id=None, company_match=None, profile_company=None, email=None,
         email_confidence=None, location=None, **extra) -> dict:
    return {'vendor': vendor, 'first': first, 'last': last, 'title': title,
            'linkedin': linkedin, 'public_id': public_id, 'company_match': company_match,
            'profile_company': profile_company,
            'email': _usable_email(email, account.domain), 'email_confidence': email_confidence,
            'location': location, 'extra': {k: v for k, v in extra.items() if v not in (None, '')}}


def _split_full(full: str | None) -> tuple[str, str]:
    parts = (full or '').strip().split()
    if not parts:
        return '', ''
    return parts[0], ' '.join(parts[1:])


# ------------------------------------------------------------------ vendors
#
# Each takes (treg, account, ctx, cfg) and returns (rows, status) where
# status is 'answered' (the vendor looked: rows may be empty), 'error' or
# 'skipped'. ctx carries the company facts step 1 found.


def _harvest_leads(treg, account, ctx, cfg):
    if not account.linkedin:
        return [], 'skipped'
    titles = ','.join(cfg['titles'][:70])
    items: list[dict] = []
    for page in range(1, cfg.get('harvest_pages', 2) + 1):
        r = treg.call('harvestapi.linkedin.leads.search', tag=account.domain, query={
            'currentCompanies': account.linkedin, 'currentJobTitles': titles, 'page': page})
        if not r.ok or not isinstance(r.body, dict):
            return ([], 'error') if page == 1 else (items, 'answered')
        items.extend(i for i in (r.body.get('elements') or []) if isinstance(i, dict))
        total = ((r.body.get('pagination') or {}).get('totalElements')) or 0
        if total <= page * 25:
            break
    ctx['harvest_items'] = items
    return [{'vendor': 'harvest', 'item': i} for i in items], 'answered'


def _icypeas(treg, account, ctx, cfg):
    names = [n for n in dict.fromkeys([ctx.get('li_name'), account.name]) if n]
    chosen = None
    for name in names:   # the free count route picks the name Icypeas knows
        r = treg.call('icypeas.people.search.count', method='POST', tag=account.domain,
                      body={'query': {'currentCompanyName': {'include': [name]}}})
        if r.ok and isinstance(r.body, dict) and (r.body.get('total') or 0) > 0:
            chosen = name
            break
    if chosen is None:
        return [], 'answered'
    r = treg.call('icypeas.people.search', method='POST', tag=account.domain, body={
        'query': {'currentCompanyName': {'include': [chosen]},
                  'currentJobTitle': {'include': cfg['titles']}},
        'pagination': {'size': cfg.get('icypeas_size', 50)}})
    if not r.ok or not isinstance(r.body, dict):
        return [], 'error'
    rows = []
    for lead in r.body.get('leads') or []:
        first, last = split_name(lead.get('firstname'), lead.get('lastname'))
        rows.append(_row('icypeas', account, first=first, last=last, title=lead.get('lastJobTitle'),
                         linkedin=lead.get('profileUrl'),
                         company_match=_match(account, website=lead.get('lastCompanyWebsite')),
                         profile_company=lead.get('lastCompanyName'), location=lead.get('address'),
                         start_date=lead.get('lastJobStartDate'), headline=lead.get('headline')))
    return rows, 'answered'


def _hunter(treg, account, ctx, cfg):
    r = treg.call('hunter.companies.emails', tag=account.domain, query={
        'domain': account.domain, 'limit': cfg.get('hunter_limit', 30), 'type': 'personal'})
    if not r.ok or not isinstance(r.body, dict):
        return [], 'error'
    data = r.body.get('data') or {}
    ctx['hunter_pattern'] = data.get('pattern')
    ctx['hunter_accept_all'] = data.get('accept_all')
    rows = []
    for e in data.get('emails') or []:
        if not (e.get('first_name') and e.get('last_name')):
            continue
        rows.append(_row('hunter', account, first=e.get('first_name'), last=e.get('last_name'),
                         title=e.get('position'), linkedin=e.get('linkedin'), company_match=True,
                         email=e.get('value'), email_confidence=e.get('confidence'),
                         seniority=e.get('seniority'), department=e.get('department'),
                         hunter_status=(e.get('verification') or {}).get('status')))
    return rows, 'answered'


def _quickenrich(treg, account, ctx, cfg):
    rows = []
    for page in range(1, cfg.get('quickenrich_pages', 2) + 1):
        r = treg.call('quickenrich.people.search.domain', tag=account.domain,
                      query={'company_url': account.domain, 'page': page})
        if not r.ok or not isinstance(r.body, dict):
            return (rows, 'answered') if page > 1 else ([], 'error')
        data = r.body.get('data') or []
        for e in data:
            rows.append(_row('quickenrich', account, first=e.get('first_name'),
                             last=e.get('last_name'), title=e.get('title'),
                             linkedin=e.get('employee_linkedin'),
                             company_match=_match(account, website=e.get('company_url')),
                             profile_company=e.get('company_name'), email=e.get('email'),
                             location=e.get('city'), phone=bool(e.get('employee_phone')),
                             email_verified_on=e.get('email_verification_date')))
        if len(data) < 20:
            break
    return rows, 'answered'


def _leadmagic(treg, account, ctx, cfg):
    r = treg.call('leadmagic.x.employee-finder', method='POST', tag=account.domain,
                  body={'company_domain': account.domain, 'limit': cfg.get('leadmagic_limit', 50)})
    if not r.ok or not isinstance(r.body, dict):
        return [], 'error'
    rows = []
    for e in r.body.get('data') or []:
        first, last = e.get('first_name'), e.get('last_name')
        if not (first or last):
            first, last = _split_full(e.get('full_name'))
        rows.append(_row('leadmagic', account, first=first, last=last, title=e.get('title'),
                         linkedin=e.get('profile_url'),
                         company_match=_match(account, website=e.get('website')),
                         profile_company=e.get('company_name'), seniority=e.get('job_level'),
                         headline=e.get('headline')))
    return rows, 'answered'


def _dropleads(treg, account, ctx, cfg):
    r = treg.call('dropleads.people.search', method='POST', tag=account.domain, body={
        'filters': {'companyDomains': [account.domain], 'jobTitles': cfg['titles']},
        'pagination': {'page': 1, 'limit': cfg.get('dropleads_limit', 50)}})
    if not r.ok or not isinstance(r.body, dict):
        return [], 'error'
    rows = []
    for e in ((r.body.get('data') or {}).get('leads') or []):
        first = e.get('firstName') or e.get('first_name')
        last = e.get('lastName') or e.get('last_name')
        if not (first or last):
            first, last = _split_full(e.get('fullName'))
        rows.append(_row('dropleads', account, first=first, last=last, title=e.get('title'),
                         linkedin=e.get('linkedinUrl') or e.get('linkedin_url'),
                         profile_company=e.get('companyName') or e.get('organization_name'),
                         email=e.get('email'), company_size=e.get('companySize'),
                         location=', '.join(x for x in (e.get('city'), e.get('state')) if x)))
    return rows, 'answered'


def _leadsforge(treg, account, ctx, cfg):
    r = treg.call('leadsforge.people.search', method='POST', tag=account.domain, body={
        'companyDomains': {'include': [account.domain]},
        'leadJobTitles': {'include': cfg['titles']},
        'limit': cfg.get('leadsforge_limit', 50)})
    if not r.ok or not isinstance(r.body, dict):
        return [], 'error'
    rows = []
    for e in r.body.get('leads') or []:
        company = e.get('company') or {}
        loc = e.get('location') or {}
        rows.append(_row('leadsforge', account, first=e.get('firstName'), last=e.get('lastName'),
                         title=e.get('jobTitle'),
                         linkedin=e.get('linkedinUrl') or e.get('linkedInUrl') or e.get('linkedin'),
                         company_match=_match(account, website=company.get('domain') or company.get('website')),
                         profile_company=company.get('name'),
                         location=', '.join(x for x in (loc.get('city'), loc.get('state')) if x)))
    return rows, 'answered'


def _prospeo(treg, account, ctx, cfg):
    r = treg.call('prospeo.people.search', method='POST', tag=account.domain, body={
        'page': 1, 'filters': {
            'company': {'websites': {'include': [account.domain]}},
            'person_job_title': {'include': cfg['title_keywords'], 'match_mode': 'CONTAINS'}}})
    if not isinstance(r.body, dict) or (not r.ok and r.status != 400):
        return [], 'error'
    if r.body.get('error'):
        # NO_RESULTS is an answer (free); anything else is a failure to answer
        return ([], 'answered') if str(r.body.get('error_code', '')).upper() == 'NO_RESULTS' else ([], 'error')
    rows = []
    for res in r.body.get('results') or []:
        p, c = res.get('person') or {}, res.get('company') or {}
        loc = p.get('location') or {}
        rows.append(_row('prospeo', account, first=p.get('first_name'), last=p.get('last_name'),
                         title=p.get('current_job_title'), linkedin=p.get('linkedin_url'),
                         company_match=_match(account, website=c.get('domain') or c.get('website')),
                         profile_company=c.get('name'),
                         location=', '.join(x for x in (loc.get('city'), loc.get('state')) if x)))
    return rows, 'answered'


def _crustdata(treg, account, ctx, cfg):
    field_ = cfg.get('crustdata_title_field')
    if not field_:
        return [], 'skipped'
    r = treg.call('crustdata.people.search', method='POST', tag=account.domain, body={
        'filters': {'op': 'and', 'conditions': [
            {'field': 'experience.employment_details.current.company_website_domain',
             'type': '=', 'value': account.domain},
            {'field': field_, 'type': 'in', 'value': cfg['title_keywords']}]},
        'limit': cfg.get('crustdata_limit', 25)})
    if not r.ok or not isinstance(r.body, dict):
        return [], 'error'
    rows = []
    for p in r.body.get('profiles') or []:
        b = p.get('basic_profile') or {}
        first, last = _split_full(b.get('name'))
        social = (p.get('social_handles') or {}).get('professional_network_identifier') or {}
        rows.append(_row('crustdata', account, first=first, last=last, title=b.get('current_title'),
                         linkedin=social.get('profile_url'), company_match=True,
                         location=(b.get('location') or {}).get('full_location')))
    return rows, 'answered'


TIER1 = {
    'harvest': _harvest_leads, 'icypeas': _icypeas, 'hunter': _hunter,
    'quickenrich': _quickenrich, 'leadmagic': _leadmagic, 'dropleads': _dropleads,
    'leadsforge': _leadsforge, 'prospeo': _prospeo, 'crustdata': _crustdata,
}


def _gap_fill(treg, account, cfg, levels: list[str]):
    rows, asked = [], []
    for level in levels:
        titles = (cfg.get('gap_titles') or {}).get(level)
        if not titles:
            continue
        asked.append(level)
        r = treg.call('findymail.search.employees', method='POST', tag=account.domain, body={
            'website': account.domain, 'job_titles': titles, 'count': cfg.get('gap_count', 2)})
        if not r.ok or not isinstance(r.body, list):
            continue
        for e in r.body:
            first, last = _split_full(e.get('name'))
            rows.append(_row('findymail', account, first=first, last=last, title=e.get('jobTitle'),
                             linkedin=e.get('linkedinUrl'),
                             company_match=_match(account, website=e.get('companyWebsite')),
                             profile_company=e.get('companyName'), gap_level=level))
    return rows, asked


# ------------------------------------------------------------------ station


def _to_record(account: Account, row: dict, seq: int) -> TregRecord:
    if row['vendor'] == 'harvest':
        base = parse_item(account, row['item'], 'X', seq)
        rec = TregRecord(**{f: getattr(base, f) for f in SourceRecord.__dataclass_fields__})
        rec.vendors = ['harvest']
        positions = row['item'].get('currentPositions') or []
        if positions:
            rec.extra = {k: v for k, v in {
                'start': (positions[0].get('startedOn') or {}),
                'location': (row['item'].get('location') or {}).get('linkedinText')}.items() if v}
        return rec
    first, last = split_name(row['first'], row['last'])
    linkedin, urn = linkedin_profile_url(row['linkedin'], row.get('public_id'))
    return TregRecord(
        account=account, source='linkedin' if linkedin else 'website', first_name=first,
        last_name=last, job_title=row['title'] or None, linkedin=linkedin, urn=urn,
        profile_company=row['profile_company'], company_match=row['company_match'],
        current=True, pulls=['X'],
        # where an address came from rides as its page, like a team-page email
        page_url=f"treg:{row['vendor']}" if (row['email'] or not linkedin) else None,
        email=row['email'], seq=seq, vendors=[row['vendor']],
        email_confidence=row['email_confidence'],
        extra={**row['extra'], **({'location': row['location']} if row['location'] else {})})


def _key_for(record: TregRecord) -> str | None:
    """The pull key a record counts under, or None when the rules already
    rule its title out."""
    persona, reason = persona_for_title(record.job_title or '')
    if persona is None and reason not in _KEEP_REASONS:
        return None
    return _KEY_FOR_PERSONA.get(persona, 'X')


def _absorb(into: TregRecord, other: TregRecord) -> None:
    for v in other.vendors:
        if v not in into.vendors:
            into.vendors.append(v)
    if not into.email and other.email:
        into.email, into.email_confidence = other.email, other.email_confidence
    if not into.job_title and other.job_title:
        into.job_title = other.job_title
    if into.company_match is None and other.company_match is not None:
        into.company_match = other.company_match
    for k, v in other.extra.items():
        into.extra.setdefault(k, v)


def _collapse_variants(records: list[TregRecord]) -> tuple[list[TregRecord], int]:
    """One person per human inside an account. Vendors spell one person
    several ways ("Jeff" / "Jeffrey Goldstein", "Mike" / "Michael Williams",
    a slug URL from one vendor and a URN from another): two records whose
    names match at `models.match_name_key`'s tiers (exact, no-space, same
    last name + first initial) AND whose titles read as the same persona are
    one person. The survivor is the one with a public LinkedIn URL, then the
    most vendors; it absorbs the other's vendors, email and extras. Pilot
    2026-10-13: 3 of 19 people were such twins, each paid for twice."""
    def rank(r: TregRecord):
        public = bool(r.linkedin) and '/in/ACw' not in r.linkedin
        return (0 if public else 1 if r.linkedin else 2, -len(r.vendors))
    survivors: list[TregRecord] = []
    merged = 0
    for rec in sorted(records, key=rank):
        persona = persona_for_title(rec.job_title or '')[0]
        twin = None
        keys = [s.key for s in survivors]
        found, _tier = match_name_key(rec.key, keys)
        if found is not None and keys.count(found) == 1:
            cand = survivors[keys.index(found)]
            if persona_for_title(cand.job_title or '')[0] == persona:
                twin = cand
        if twin is None:
            survivors.append(rec)
            continue
        _absorb(twin, rec)
        merged += 1
    order = {id(r): i for i, r in enumerate(records)}
    survivors.sort(key=lambda r: order[id(r)])
    return survivors, merged


def _search_account(treg, account: Account, cfg: dict) -> dict:
    ctx: dict = {}
    if account.linkedin:
        r = treg.call('harvestapi.linkedin.company.profile', tag=account.domain,
                      query={'url': account.linkedin})
        element = (r.body or {}).get('element') if r.ok and isinstance(r.body, dict) else None
        if isinstance(element, dict):
            ctx['li_name'] = element.get('name')
            ctx['li_website'] = element.get('website')
            ctx['li_employees'] = element.get('employeeCount')
    vendors = [v for v in cfg['vendors'] if v in TIER1]
    with ThreadPoolExecutor(max_workers=len(vendors) or 1) as pool:
        futures = {v: pool.submit(TIER1[v], treg, account, ctx, cfg) for v in vendors}
        outcome = {}
        for v, f in futures.items():
            try:
                outcome[v] = f.result()
            except Exception as error:  # an adapter bug never sinks the account
                outcome[v] = ([], f'error: {type(error).__name__}: {str(error)[:120]}')
    rows = [row for v in vendors for row in outcome[v][0]]
    status = {v: outcome[v][1] for v in vendors}
    return {'ctx': ctx, 'rows': rows, 'status': status}


def run_pulls(accounts: list[Account], stage, *, treg, config: dict, budget: Budget,
              suffix: str = '', stats: dict | None = None
              ) -> tuple[list[SourceRecord], dict[str, dict[str, str]]]:
    """`pulls.run_pulls`' contract on treg (module docstring). `stats`, when
    given, receives per-account vendor detail for the run report."""
    cfg = config['treg_people']
    rows_ids = [(a, k) for a in accounts for k in TREG_KEYS]
    stage.arrive([pull_row_id(a, k, suffix) for a, k in rows_ids])
    status: dict[str, dict[str, str]] = {a.domain: {} for a in accounts}

    def stop_all(account: Account, reason: str, detail: str = '') -> None:
        for key in TREG_KEYS:
            stage.stop(pull_row_id(account, key, suffix), reason, detail=detail)
            status[account.domain][key] = reason

    runnable = []
    reserved = 0.0
    for account in accounts:
        if treg is None:
            stop_all(account, 'linkedin:actor_failed', 'TREG_TOKEN not set')
            continue
        est = cfg.get('est_usd_per_account', 0.6)
        if budget.spent_usd + reserved + est > budget.cap_usd:
            stop_all(account, 'linkedin:budget_exceeded', f'est ${est:.2f}')
            continue
        reserved += est
        runnable.append(account)

    spent_before = treg.spent_usd if treg is not None else 0.0
    results: dict[str, dict] = {}
    if runnable:
        with ThreadPoolExecutor(max_workers=max(1, min(cfg.get('max_concurrent_accounts', 6),
                                                        len(runnable)))) as pool:
            futures = {a.domain: pool.submit(_search_account, treg, a, cfg) for a in runnable}
            for domain, f in futures.items():
                try:
                    results[domain] = f.result()
                except Exception as error:
                    results[domain] = {'ctx': {}, 'rows': [], 'status': {'all': f'error: {error}'}}

    records: list[SourceRecord] = []
    for account in runnable:
        res = results[account.domain]
        by_id: dict[str, TregRecord] = {}
        dropped = 0
        seq = 0

        def add(row_list):
            nonlocal dropped, seq
            for row in row_list:
                rec = _to_record(account, row, seq)
                seq += 1
                key = _key_for(rec)
                if key is None:
                    dropped += 1
                    continue
                rec.pulls = [key]
                existing = by_id.get(rec.ledger_id)
                if existing is not None:
                    _absorb(existing, rec)
                else:
                    by_id[rec.ledger_id] = rec

        add(res['rows'])
        levels = {level_for(p) for p in (persona_for_title(r.job_title or '')[0]
                                          for r in by_id.values()) if p}
        missing = [lvl for lvl in cfg.get('gap_levels', ['L4', 'L3', 'L2']) if lvl not in levels]
        gap_rows, asked = _gap_fill(treg, account, cfg, missing) if missing else ([], [])
        add(gap_rows)
        res['status']['findymail_gap'] = f"asked {','.join(asked)}" if asked else 'not needed'

        account_records, twins = _collapse_variants(list(by_id.values()))
        answered = any(s == 'answered' for s in res['status'].values())
        for key in TREG_KEYS:
            row_id = pull_row_id(account, key, suffix)
            # E (the seniority pull) and X (owner titles) are both C-suite here:
            # one search answers both, the records count once, under X
            wanted = 'X' if key == 'E' else key
            if not answered:
                stage.stop(row_id, 'linkedin:actor_failed',
                           detail='; '.join(f'{v}={s}' for v, s in res['status'].items())[:300])
                status[account.domain][key] = 'linkedin:actor_failed'
            elif not any(r.pulls and r.pulls[0] == wanted for r in account_records):
                stage.stop(row_id, 'linkedin:empty')
                status[account.domain][key] = 'linkedin:empty'
            else:
                stage.pass_on(row_id)
                status[account.domain][key] = 'passed'
        records.extend(account_records)
        if stats is not None:
            per_vendor: dict[str, dict] = {}
            for r in account_records:
                for v in r.vendors:
                    s = per_vendor.setdefault(v, {'people': 0, 'emails': 0})
                    s['people'] += 1
                    s['emails'] += 1 if r.email else 0
            stats[account.domain] = {
                'people': [{'name': r.full_name, 'key': r.key, 'title': r.job_title,
                            'linkedin': r.linkedin, 'vendors': r.vendors, 'email': r.email,
                            'email_confidence': r.email_confidence, 'extra': r.extra}
                           for r in account_records],
                'vendor_status': res['status'], 'people_by_vendor': per_vendor,
                'kept': len(account_records), 'dropped_non_target': dropped,
                'name_twins_merged': twins,
                'raw_rows': len(res['rows']) + len(gap_rows), 'gap_levels_asked': asked,
                'company': {k: v for k, v in res['ctx'].items() if k != 'harvest_items'}}

    if treg is not None:
        budget.charge('treg_people', usd=round(treg.spent_usd - spent_before, 6))
    return records, status
