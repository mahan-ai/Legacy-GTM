"""
`python3 -m tools.finder find` — find the target people once per account
(contract C1, `context/process/15-process-upgrade-build.md`).

Why this path exists: the old `run` path paid to look up emails for a
50-profile roster before anyone knew who would be contacted, and its role
map dropped most executives. `find` pays only for names: four persona
LinkedIn pulls plus the firm's own team pages, a persona label, a merge
across sources. Emails come later, only for the people the planner picks
(`contact`, C4). Nothing here looks up, guesses or verifies an email, and
nothing writes to Attio; `tools/ingest` banks the CSV (C2).

Eight ledger stations, one report:

    account   acct:<domain>          the file line resolves to an Attio company (+ its banked people)
    identity  acct:<domain>          the homepage, fetched once: the firm's own name and LinkedIn link (C8)
    linkedin  pull:<domain>:<E|L|O|X> four persona pulls per account; when all four answer empty
                                     (or there is no page), one repair and pull:<domain>:<key>:r (C9)
    website   site:<domain>          team pages (or one Exa search) read by the cheap model
    extract   xr:<domain>:<i>        each name the model read is literally on the page
    label     SourceRecord.ledger_id persona from the title (rules, model tail)
    merge     SourceRecord.ledger_id one person per group of source records
    result    acct:<domain>          every source that applies ran -> the account is marked searched

`find_batch(...)` takes every outside effect as an argument (or builds it
from `--fixtures`), so tests run the whole thing offline.

`python3 -m tools.finder identity` (C9) runs only the first two stations:
free homepage fetches, no pulls, no Exa, no model, and writes the name and
LinkedIn corrections it would make to `<date>-<label>-identity.csv`.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from ..ingest import report as report_mod
from ..ingest.attio import Attio
from ..ingest.ledger import Ledger, LedgerError
from . import accounts as accounts_mod
from . import http as http_mod
from . import identity as identity_mod
from . import merge as merge_mod
from . import persona as persona_mod
from . import pulls as pulls_mod
from . import teampage as teampage_mod
from .budget import Budget
from .config import load as load_config
from .http import Page
from .identity import Identity
from .models import Account, FoundPerson, SourceRecord, bare_domain
from .reasons import FIND_FLAGS, FIND_REASONS, FIND_STAGES

FIND_CSV_COLUMNS = ('first_name', 'last_name', 'full_name', 'job_title', 'linkedin',
                    'company_domain', 'company_name', 'persona', 'target_level', 'role_type',
                    'found_via', 'source_list')
# C1 as extended by C9: the first three columns unchanged and first; the
# rest carry the identity station's corrections for the ingest stamp (C10).
ACCOUNTS_CSV_COLUMNS = ('record_id', 'company_domain', 'people_found', 'attio_name', 'site_name',
                        'name_action', 'attio_linkedin', 'linkedin', 'linkedin_action')
IDENTITY_CSV_COLUMNS = ('record_id', 'company_domain', 'attio_name', 'site_name', 'name_source',
                        'name_action', 'attio_linkedin', 'linkedin', 'linkedin_source',
                        'linkedin_action', 'detail')
BATCH_CAP = 25  # accounts per batch, the hard rule of 2026-09-15 (decisions.md)

# A source that could not run (a budget stop, a failed actor, no model, a
# model or Exa error) is not an answer. The account keeps the people every
# other source found (they are in the people CSV and get banked), but it
# stops `result:source_failed` and stays out of the accounts CSV, so
# people_found_at is not stamped and the planner sends it back to find
# (2026-10-08). Until then (I6, 2026-10-05) such an account was stamped
# searched to save its pulls, and a $0.10 cap that skipped the O and X pulls
# on 181 accounts (2026-10-07/08) marked every one of them searched for
# good. A `linkedin:empty` or `website:no_people` is an answer: the source
# ran and found nobody. A pull that cannot apply
# (`linkedin:no_company_linkedin`) is neither an answer nor a failure.
_FAILED_PULL = ('linkedin:actor_failed', 'linkedin:budget_exceeded')
_FAILED_SITE = ('website:budget_exceeded', 'website:model_unavailable',
                'website:model_error', 'website:exa_failed')
_NOT_APPLICABLE = ('linkedin:no_company_linkedin',)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _slugify(label: str) -> str:
    # Same rule as tools/ingest/report.py, so the CSVs and the report share a stem.
    slug = re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-')
    return slug or 'run'


# ------------------------------------------------------------------ clients


def _real_clients() -> dict:
    """Real services, read-only where it matters: Attio is a dry-run client
    used for reads; Apify is None when no token is set, so every pull stops
    with a reason instead of the run crashing."""
    from .apify import ApifyClient, ApifyError
    from .model import OpenRouterModel
    try:
        apify = ApifyClient()
    except ApifyError:
        apify = None
    return {
        'attio': Attio(dry_run=True),
        'apify': apify,
        'fetch': http_mod.urllib_get,
        'exa_transport': http_mod.urllib_transport,
        'exa_key': os.environ.get('EXA_API_KEY'),
        'model': OpenRouterModel(),
    }


def _clients(clients: dict | None, fixtures_dir: str | None, cfg: dict) -> dict:
    if clients is not None:
        return clients
    if fixtures_dir:
        from .find_fixtures import build_fixture_clients
        return build_fixture_clients(fixtures_dir, cfg)
    return _real_clients()


# ----------------------------------------------------------------- stations


def _account_station(stage, pairs: list[tuple[dict, Account | None]],
                     bank_error: str | None = None) -> list[Account]:
    """Every ref arrives once; an unusable one stops with its reason. When
    the banked-people read failed, every account stops before any spend."""
    searched: list[Account] = []
    for ref, account in pairs:
        row = f"acct:{ref.get('domain') or ref.get('raw') or ''}"
        stage.arrive(row)
        if ref.get('repeats'):
            stage.flag(row, 'account:duplicate_in_file', detail=f"{ref['repeats']} more line(s)")
        if not ref.get('domain'):
            stage.stop(row, 'account:no_domain', detail=str(ref.get('raw') or '')[:200])
            continue
        if account is None:
            stage.stop(row, 'account:not_in_attio')
            continue
        if bank_error is not None:
            stage.stop(row, 'account:bank_read_failed', detail=bank_error[:200])
            continue
        if ref.get('record_id') and ref['record_id'] != account.record_id:
            stage.flag(row, 'account:record_id_mismatch',
                       detail=f"file {ref['record_id']} -> attio {account.record_id}")
        stage.pass_on(row)
        searched.append(account)
    return searched


def _identity_station(stage, searched: list[Account], *, fetch, config: dict
                      ) -> tuple[dict[str, Identity], dict[str, tuple[Page, int]], list[Account]]:
    """The homepage is fetched here, once, in a thread pool; the website
    reader reuses it. Flags say what the identity station would correct.
    When Attio has no company page and the homepage links exactly one, the
    pulls use it (`account.linkedin` is set to it). An account whose
    identity can't be confirmed (`unverified`) stops `identity:unverified`
    and is binned: no pulls, no spend (Luka, 2026-10-05).
    Returns ({domain: Identity}, {domain: fetch_home answer}, binned)."""
    stage.arrive([a.ledger_id for a in searched])
    workers = max(1, min(config['team_pages']['max_concurrent'], len(searched) or 1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        homes = list(pool.map(lambda a: teampage_mod.fetch_home(a, fetch=fetch), searched))
    identities: dict[str, Identity] = {}
    binned: list[Account] = []
    for account, (home, _errors) in zip(searched, homes):
        ident = identity_mod.site_identity(account, home)
        identities[account.domain] = ident
        row = account.ledger_id
        if ident.name_action == 'unverified':
            shown = f"site: {ident.site_name}; " if ident.site_name else ''
            stage.stop(row, 'identity:unverified', detail=(shown + ident.detail)[:300])
            binned.append(account)
            continue
        if ident.name_action == 'write':
            stage.flag(row, 'identity:name_fix', detail=f'{ident.attio_name} -> {ident.site_name}')
        if ident.linkedin_source == 'homepage':
            stage.flag(row, 'identity:linkedin_from_homepage', detail=ident.linkedin or '')
            account.linkedin = ident.linkedin
        stage.pass_on(row)
    return identities, {a.domain: home for a, home in zip(searched, homes)}, binned


_REPAIR_ON = ('linkedin:empty', 'linkedin:no_company_linkedin')


def _needs_repair(status: dict[str, str]) -> bool:
    """All four pulls answered empty, or none could run for want of a page."""
    codes = {status.get(key) for key in pulls_mod.PULL_KEYS}
    return len(codes) == 1 and codes.pop() in _REPAIR_ON


def _repair_step(stage, searched: list[Account], identities: dict[str, Identity],
                 homes: dict[str, tuple[Page, int]], pull_status: dict, *, clients: dict,
                 config: dict, budget: Budget) -> list[SourceRecord]:
    """Repair on empty (C9): at most one repair per account per run, in the
    main thread, in input order. The homepage link first (free), else one
    Exa company search ($0.007, gated: no room in the budget = no search).
    A different page found -> the four pulls run once more on it, ledgered
    `pull:<domain>:<key>:r`, and their status replaces the first set's for
    the result stage. Flags sit on the account's first pull row. Returns
    the second set's records."""
    repaired: list[Account] = []
    for account in searched:
        if not _needs_repair(pull_status.get(account.domain, {})):
            continue
        before = identities[account.domain]
        key = clients.get('exa_key')
        if budget.would_exceed('exa_company'):
            key = None
        after, usd = identity_mod.repair_linkedin(
            account, before, homes[account.domain][0], transport=clients['exa_transport'],
            api_key=key, config=config)
        if usd:
            budget.charge('exa_company', usd=usd)
        identities[account.domain] = after
        row = pulls_mod.pull_row_id(account, pulls_mod.PULL_KEYS[0])
        if after.linkedin and not identity_mod.same_page(after.linkedin, before.linkedin):
            stage.flag(row, 'linkedin:repaired',
                       detail=f"{before.linkedin or 'none'} -> {after.linkedin}")
            account.linkedin = after.linkedin
            repaired.append(account)
        else:
            stage.flag(row, 'linkedin:repair_none',
                       detail=after.detail.rsplit('; ', 1)[-1][:300])
    if not repaired:
        return []
    records, status = pulls_mod.run_pulls(repaired, stage, apify=clients.get('apify'),
                                          config=config, budget=budget, suffix=':r')
    pull_status.update(status)
    return records


def _sources(account: Account, pull_status: dict,
             site_status: dict) -> tuple[list[str], list[str]]:
    """(answered, failed) source names for one account. A source is answered
    when it ran and said who is (or is not) there, failed when it could not
    run; a pull that cannot apply to the account is in neither list."""
    answered: list[str] = []
    failed: list[str] = []
    for key in pulls_mod.PULL_KEYS:
        code = pull_status.get(account.domain, {}).get(key)
        if code in _FAILED_PULL:
            failed.append(f"linkedin:{key} {code.split(':', 1)[1]}")
        elif code is not None and code not in _NOT_APPLICABLE:
            answered.append(f'linkedin:{key}')
    site = site_status.get(account.domain)
    if site in _FAILED_SITE:
        failed.append(site)
    elif site is not None:
        answered.append('website')
    return answered, failed


def _result_station(stage, searched: list[Account], pull_status: dict, site_status: dict,
                    unanswered: dict[str, int], counts: dict[str, int]
                    ) -> tuple[list[Account], list[dict], list[dict]]:
    """Returns (complete, incomplete, partial). `complete` goes to the
    accounts CSV: the accounts where every source that applies answered.
    `incomplete` lists the accounts where a source could not run, stopped
    `result:source_failed` with the failed sources in the detail: they stay
    out of the accounts CSV, so they are searched again; `people_found` is
    how many people the sources that did answer found (still in the people
    CSV, still banked). `partial` the complete accounts with rows the
    persona model did not answer."""
    complete: list[Account] = []
    incomplete: list[dict] = []
    partial: list[dict] = []
    for account in searched:
        row = f'acct:{account.domain}'
        stage.arrive(row)
        answered, failed = _sources(account, pull_status, site_status)
        if failed or not answered:
            detail = '; '.join(failed) or 'no source answered'
            stage.stop(row, 'result:source_failed', detail=detail)
            incomplete.append({'domain': account.domain, 'detail': detail,
                               'people_found': counts.get(account.domain, 0)})
            continue
        if unanswered.get(account.domain):
            detail = f'label: {unanswered[account.domain]} row(s) the model did not answer'
            stage.flag(row, 'result:labels_unanswered', detail=detail)
            partial.append({'domain': account.domain, 'detail': detail})
        stage.pass_on(row)
        complete.append(account)
    return complete, incomplete, partial


def _pulls_usd(config: dict) -> float:
    """What the budget gate prices the four pulls of one account at."""
    pulls, unit = config['persona_pulls'], config['unit_cost_usd']
    return sum(pulls['expected_profiles'][key] * unit['persona_profile'] + unit['persona_pull_run']
               for key in pulls_mod.PULL_KEYS)


def _budget_skips(ledger, model_stats: dict, incomplete: list[dict], cap_usd: float) -> dict:
    """What the budget cap skipped: LinkedIn pulls (repair pulls included),
    website reads and persona-model rows, plus the accounts left unsearched
    because of it. The report's `budget_skipped`, and the warning line."""
    pulls = [s['id'] for s in ledger.stage('linkedin').to_dict()['stopped']
             if s['reason'] == 'linkedin:budget_exceeded']
    by_pull = _count(rid.split(':')[2] for rid in pulls)
    website = sum(1 for s in ledger.stage('website').to_dict()['stopped']
                  if s['reason'] == 'website:budget_exceeded')
    return {
        'cap_usd': cap_usd,
        'pulls': len(pulls),
        'by_pull': dict(sorted(by_pull.items())),
        'website': website,
        'label_rows': (model_stats.get('skipped') or {}).get('budget', 0),
        'accounts': [a['domain'] for a in incomplete if 'budget_exceeded' in a['detail']],
    }


def _budget_warning(skips: dict, config: dict) -> str | None:
    """One loud line when the cap stopped a source, or None."""
    if not (skips['pulls'] or skips['website'] or skips['label_rows']):
        return None
    parts = []
    if skips['pulls']:
        keys = ', '.join(f'{k} {n}' for k, n in skips['by_pull'].items())
        parts.append(f"{skips['pulls']} LinkedIn pull(s) ({keys})")
    if skips['website']:
        parts.append(f"{skips['website']} website read(s)")
    if skips['label_rows']:
        parts.append(f"{skips['label_rows']} persona-model row(s)")
    n = len(skips['accounts'])
    return (f"[find] WARNING: the ${skips['cap_usd']:.2f} budget cap skipped {', '.join(parts)}; "
            f"{n} account(s) are NOT marked searched and come back in a later find. "
            f"The four pulls alone are priced at ${_pulls_usd(config):.3f} an account: "
            f"raise --cap-usd")


# ------------------------------------------------------------------ outputs


def _write_people_csv(path: str, people: list[FoundPerson], source_list: str) -> None:
    with open(path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=FIND_CSV_COLUMNS)
        writer.writeheader()
        for p in people:
            writer.writerow({
                'first_name': p.first_name, 'last_name': p.last_name, 'full_name': p.full_name,
                'job_title': p.job_title, 'linkedin': p.linkedin or '',
                'company_domain': p.account.domain, 'company_name': p.account.name,
                'persona': p.persona, 'target_level': p.target_level, 'role_type': p.role_type,
                'found_via': p.found_via, 'source_list': source_list,
            })


def _identity_row(account: Account, ident: Identity | None, columns: tuple) -> dict:
    """The identity columns of one account; blanks when no identity was read."""
    values = {'record_id': account.record_id, 'company_domain': account.domain}
    if ident is not None:
        values.update({k: v or '' for k, v in vars(ident).items() if k != 'domain'})
    return {c: values.get(c, '') for c in columns}


def _write_accounts_csv(path: str, complete: list[Account], counts: dict[str, int],
                        identities: dict[str, Identity], binned: list[Account]) -> None:
    """Every searched account, plus the binned ones with people_found blank
    (never searched for people) so the ingest stamp marks them."""
    with open(path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=ACCOUNTS_CSV_COLUMNS)
        writer.writeheader()
        for account in complete:
            row = _identity_row(account, identities.get(account.domain), ACCOUNTS_CSV_COLUMNS)
            row['people_found'] = counts.get(account.domain, 0)
            writer.writerow(row)
        for account in binned:
            row = _identity_row(account, identities.get(account.domain), ACCOUNTS_CSV_COLUMNS)
            row['people_found'] = ''
            writer.writerow(row)


def _count(values) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[value] = out.get(value, 0) + 1
    return out


def _identity_summary(identities: dict[str, Identity]) -> dict:
    """The report's identity block: action counts and every correction."""
    values = list(identities.values())
    return {
        'name_actions': _count(i.name_action for i in values),
        'linkedin_actions': _count(i.linkedin_action for i in values),
        'name_changes': [{'domain': i.domain, 'old': i.attio_name, 'new': i.site_name,
                          'source': i.name_source} for i in values if i.name_action == 'write'],
        'binned': [{'domain': i.domain, 'attio_name': i.attio_name,
                             'site_name': i.site_name, 'detail': i.detail}
                            for i in values if i.name_action == 'unverified'],
        'linkedin_changes': [{'domain': i.domain, 'old': i.attio_linkedin, 'new': i.linkedin,
                              'source': i.linkedin_source}
                             for i in values if i.linkedin_action == 'write'],
    }


def _account_stats(searched: list[Account], li: list[SourceRecord], web: list[SourceRecord],
                   people: list[FoundPerson], pull_status: dict, site_status: dict,
                   identities: dict[str, Identity]) -> list[dict]:
    stats = []
    for account in searched:
        d = account.domain
        mine_li = [r for r in li if r.account.domain == d]
        mine_people = [p for p in people if p.account.domain == d]
        stats.append({
            'domain': d,
            'record_id': account.record_id,
            'identity': {k: v for k, v in vars(identities[d]).items() if k != 'domain'}
            if d in identities else None,
            'pulls': {key: {'status': pull_status.get(d, {}).get(key),
                            'people': sum(1 for r in mine_li if key in r.pulls)}
                      for key in pulls_mod.PULL_KEYS},
            'website': site_status.get(d),
            'pages': sorted({r.page_url for r in web if r.account.domain == d and r.page_url}),
            'people_found': len(mine_people),
            'by_persona': _count(p.persona for p in mine_people),
        })
    return stats


def _cost(budget: Budget, searched: int, people: int) -> dict:
    by_kind = budget.by_kind
    total = round(budget.spent_usd, 4)
    return {
        'apify_usd': round(by_kind.get('persona_profile', 0.0), 4),
        'exa_usd': round(by_kind.get('exa_search', 0.0) + by_kind.get('exa_company', 0.0), 4),
        'llm_usd': round(by_kind.get('llm_extract', 0.0) + by_kind.get('llm_persona', 0.0), 6),
        'total_usd': total,
        'accounts_searched': searched,
        'people': people,
        'usd_per_account': round(total / searched, 4) if searched else None,
        'usd_per_person': round(total / people, 4) if people else None,
    }


# --------------------------------------------------------------- the batch


def _load_bank(attio, accounts: list[Account]) -> tuple[dict, str | None]:
    """The banked people at these accounts, or (empty, why) when the read
    fails: a failed read stops every account before any spend, because
    without it URN rows would bank as review cases and twins."""
    try:
        return accounts_mod.load_bank(attio, accounts), None
    except Exception as error:  # noqa: BLE001 — any read failure stops the batch
        return {}, f'{type(error).__name__}: {str(error)[:180]}'


def _refs(accounts_file: str | None, account_domain: str | None) -> list[dict]:
    if accounts_file:
        refs, _duplicates = accounts_mod.read_accounts_file(accounts_file)
        return refs
    domain = bare_domain(account_domain)
    ref = {'domain': domain, 'record_id': None}
    if domain is None:
        ref['raw'] = account_domain or ''
    return [ref]


def find_batch(*, accounts_file: str | None = None, account_domain: str | None = None,
               label: str, cap_usd: float | None = None, fixtures_dir: str | None = None,
               runs_directory: str | None = None, use_model: bool = True,
               clients: dict | None = None) -> tuple[int, dict]:
    """Runs the seven stations and returns `(exit_code, report)`. Exit 2 is a
    usage error caught before any spend (label already used, bad or
    oversized accounts input); 1 is an unbalanced ledger or an unwritten
    report; 0 is a clean run."""
    started = _now_iso()
    date = started[:10]
    cfg = load_config()
    if cap_usd is not None:
        cfg['usd_per_run'] = cap_usd

    run_id = f'{date}-{_slugify(label)}'
    directory = runs_directory if runs_directory is not None else report_mod.runs_dir('finder')
    people_path = os.path.join(directory, f'{run_id}-people.csv')
    accounts_path = os.path.join(directory, f'{run_id}-accounts.csv')
    if os.path.exists(people_path):
        print(f'[find] {people_path} already exists; pick a new --label so the CSV and '
              f'its report stay a pair', file=sys.stderr)
        return 2, {}

    try:
        refs = _refs(accounts_file, account_domain)
    except ValueError as error:
        print(f'[find] {error}', file=sys.stderr)
        return 2, {}
    if len(refs) > BATCH_CAP:
        print(f'[find] {len(refs)} accounts: batches are {BATCH_CAP} accounts, no more '
              f'(context/process/decisions.md, 2026-09-15); split the file', file=sys.stderr)
        return 2, {}

    budget = Budget(cfg['usd_per_run'], cfg['unit_cost_usd'])
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    for name in FIND_STAGES:
        ledger.stage(name)
    c = _clients(clients, fixtures_dir, cfg)
    model = c.get('model') if use_model else None

    searched: list[Account] = []
    li: list[SourceRecord] = []
    web: list[SourceRecord] = []
    people: list[FoundPerson] = []
    pull_status: dict = {}
    site_status: dict = {}
    model_stats: dict = {}
    identities: dict[str, Identity] = {}
    complete: list[Account] = []
    binned: list[Account] = []
    incomplete: list[dict] = []
    partial: list[dict] = []
    ledger_errors: list[LedgerError] = []
    try:
        pairs = accounts_mod.load_for_find(c['attio'], refs)
        bank, bank_error = _load_bank(c['attio'], [a for _, a in pairs if a is not None])
        searched = _account_station(ledger.stage('account'), pairs, bank_error)
        identities, homes, binned = _identity_station(ledger.stage('identity'), searched,
                                                      fetch=c['fetch'], config=cfg)
        searched = [a for a in searched if a not in binned]
        li, pull_status = pulls_mod.run_pulls(
            searched, ledger.stage('linkedin'), apify=c.get('apify'), config=cfg, budget=budget)
        li += _repair_step(ledger.stage('linkedin'), searched, identities, homes, pull_status,
                           clients=c, config=cfg, budget=budget)
        web, site_status = teampage_mod.read_team_pages(
            searched, ledger.stage('website'), ledger.stage('extract'),
            fetch=c['fetch'], exa_transport=c['exa_transport'], model=model, config=cfg,
            budget=budget, exa_key=c.get('exa_key'), use_model=use_model, homes=homes,
            exa_names={d: i.site_name for d, i in identities.items()
                       if i.name_action == 'write' and i.site_name})
        labelled = persona_mod.label_records(
            li + web, ledger.stage('label'), model=model, budget=budget, config=cfg,
            model_stats=model_stats,
            account_texts={a.domain: identity_mod.label_account_text(a, identities.get(a.domain))
                           for a in searched})
        people = merge_mod.merge_people(labelled, ledger.stage('merge'),
                                        account_order=[a.domain for a in searched], bank=bank)
        complete, incomplete, partial = _result_station(
            ledger.stage('result'), searched, pull_status, site_status,
            model_stats.get('unanswered', {}), _count(p.account.domain for p in people))
    except LedgerError as error:
        # A broken invariant is a bug; the report still persists so the
        # spend and the evidence survive it, and no CSV is written.
        ledger_errors.append(error)

    source_list = f'finder-persona-{date}'
    counts = _count(p.account.domain for p in people)
    skips = _budget_skips(ledger, model_stats, incomplete, cfg['usd_per_run'])
    if not ledger_errors:
        os.makedirs(directory, exist_ok=True)
        _write_people_csv(people_path, people, source_list)
        _write_accounts_csv(accounts_path, complete, counts, identities, binned)

    extract_calls = sum(1 for s in site_status.values()
                        if s in ('passed', 'website:no_people', 'website:model_error'))
    extra = {
        'people_csv': people_path if not ledger_errors else None,
        'accounts_csv': accounts_path if not ledger_errors else None,
        'source_list': source_list,
        'budget': budget.to_dict(),
        'model': {'used': model is not None, 'label': model_stats,
                  'extract_calls': extract_calls},
        'accounts': _account_stats(searched, li, web, people, pull_status, site_status,
                                   identities),
        'identity': _identity_summary(identities),
        'persona_counts': _count(p.persona for p in people),
        'found_via_counts': _count(p.found_via for p in people),
        'incomplete_accounts': incomplete,
        'partial_accounts': partial,
        'budget_skipped': skips,
    }
    report_path, report = report_mod.write_report(
        tool='finder', label=label, ledger=ledger, started=started, ended=_now_iso(),
        cost=_cost(budget, len(searched), len(people)), applied=False, extra=extra,
        directory=directory, ledger_errors=ledger_errors or None)

    print(ledger.render())
    warning = _budget_warning(skips, cfg)
    if warning:
        print(warning, file=sys.stderr)
    if not ledger_errors:
        print(f'[find] {len(people)} people; {len(complete)} account(s) marked searched, '
              f'{len(incomplete)} not (a source could not run: their people are in the '
              f'people CSV and still get banked, the account comes back in a later find); '
              f'{len(partial)} with persona-model rows unanswered: {people_path}',
              file=sys.stderr)
    balanced = ledger.balanced() and not ledger_errors
    return (0 if balanced and report_path is not None else 1), report


# ------------------------------------------------- the identity command (C9)


def identity_batch(*, accounts_file: str | None = None, account_domain: str | None = None,
                   label: str, fixtures_dir: str | None = None,
                   runs_directory: str | None = None,
                   clients: dict | None = None) -> tuple[int, dict]:
    """`python3 -m tools.finder identity`: the account and identity stations
    only. Free: Attio reads and one homepage fetch per account, no pulls, no
    Exa, no model, so no LinkedIn repair. Writes
    `<date>-<label>-identity.csv` (IDENTITY_CSV_COLUMNS, every account that
    resolved) and the ledgered report, and prints the name changes it
    proposes. Nothing is written to Attio: `python3 -m tools.ingest.run
    identity` does that (C10). No 25-account cap: it spends nothing.
    Exit codes as `find_batch`."""
    started = _now_iso()
    date = started[:10]
    cfg = load_config()
    run_id = f'{date}-{_slugify(label)}'
    directory = runs_directory if runs_directory is not None else report_mod.runs_dir('finder')
    csv_path = os.path.join(directory, f'{run_id}-identity.csv')
    if os.path.exists(csv_path):
        print(f'[identity] {csv_path} already exists; pick a new --label', file=sys.stderr)
        return 2, {}
    try:
        refs = _refs(accounts_file, account_domain)
    except ValueError as error:
        print(f'[identity] {error}', file=sys.stderr)
        return 2, {}

    if clients is None and not fixtures_dir:
        clients = {'attio': Attio(dry_run=True), 'fetch': http_mod.urllib_get}
    c = _clients(clients, fixtures_dir, cfg)
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    searched: list[Account] = []
    identities: dict[str, Identity] = {}
    ledger_errors: list[LedgerError] = []
    try:
        pairs = accounts_mod.load_for_find(c['attio'], refs)
        searched = _account_station(ledger.stage('account'), pairs)
        identities, _homes, _binned = _identity_station(ledger.stage('identity'), searched,
                                               fetch=c['fetch'], config=cfg)
    except LedgerError as error:
        ledger_errors.append(error)

    if not ledger_errors:
        os.makedirs(directory, exist_ok=True)
        with open(csv_path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=IDENTITY_CSV_COLUMNS)
            writer.writeheader()
            for account in searched:
                writer.writerow(_identity_row(account, identities[account.domain],
                                              IDENTITY_CSV_COLUMNS))
    summary = _identity_summary(identities)
    extra = {'identity_csv': csv_path if not ledger_errors else None, 'identity': summary}
    report_path, report = report_mod.write_report(
        tool='finder', label=label, ledger=ledger, started=started, ended=_now_iso(),
        cost={'total_usd': 0.0, 'accounts': len(searched)}, applied=False, extra=extra,
        directory=directory, ledger_errors=ledger_errors or None)

    print(ledger.render())
    print(f"[identity] names: {summary['name_actions']}; linkedin: {summary['linkedin_actions']}")
    for change in summary['name_changes']:
        print(f"[identity] name  {change['domain']}: {change['old']!r} -> {change['new']!r} "
              f"({change['source']})")
    for change in summary['linkedin_changes']:
        print(f"[identity] linkedin  {change['domain']}: {change['old'] or 'none'} -> "
              f"{change['new']}")
    if not ledger_errors:
        print(f'[identity] {csv_path}', file=sys.stderr)
    balanced = ledger.balanced() and not ledger_errors
    return (0 if balanced and report_path is not None else 1), report


# -------------------------------------------------------------------- CLI


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog='python3 -m tools.finder find')
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--accounts-file', dest='accounts_file',
                        help='accounts to search: .txt/.tsv (one per line), .csv '
                             '(company_domain or domain, record_id) or planner .json')
    target.add_argument('--account', help='search one account by domain')
    parser.add_argument('--label', required=True,
                        help='names the outputs: runs/<date>-<label>-people.csv and -accounts.csv')
    parser.add_argument('--cap-usd', type=float, default=None, dest='cap_usd',
                        help="override config.json's usd_per_run for this run (soft cap)")
    parser.add_argument('--fixtures', default=None,
                        help='replay mode: every service answers from this directory, no network')
    parser.add_argument('--runs-dir', default=None, dest='runs_dir', help=argparse.SUPPRESS)
    parser.add_argument('--no-model', action='store_true', dest='no_model',
                        help='skip the cheap model: team pages are not read and titles the '
                             'rules cannot decide stop label:unclassified')
    return parser.parse_args(argv)


def identity_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python3 -m tools.finder identity')
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--accounts-file', dest='accounts_file',
                        help='accounts to read, the same formats `find` takes')
    target.add_argument('--account', help='one account by domain')
    parser.add_argument('--label', required=True,
                        help='names the outputs: runs/<date>-<label>-identity.csv and the report')
    parser.add_argument('--fixtures', default=None,
                        help='replay mode: Attio and pages answer from this directory')
    parser.add_argument('--runs-dir', default=None, dest='runs_dir', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    exit_code, _report = identity_batch(
        accounts_file=args.accounts_file, account_domain=args.account, label=args.label,
        fixtures_dir=args.fixtures, runs_directory=args.runs_dir)
    return exit_code


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    exit_code, _report = find_batch(
        accounts_file=args.accounts_file, account_domain=args.account, label=args.label,
        cap_usd=args.cap_usd, fixtures_dir=args.fixtures, runs_directory=args.runs_dir,
        use_model=not args.no_model)
    return exit_code


if __name__ == '__main__':
    sys.exit(main())
