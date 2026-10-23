"""
`python3 -m tools.finder find` — find the target people once per account
(contract C1, `context/process/15-process-upgrade-build.md`).

Why this path exists: the old `run` path paid to look up emails for a
50-profile roster before anyone knew who would be contacted, and its role
map dropped most executives. `find` pays only for names: the persona
LinkedIn pulls (one merged search since 2026-10-14, `pulls.py`) plus the
firm's own team pages, a persona label, a merge across sources. Emails come
later, only for the people the planner picks (`contact`, C4). Nothing here
looks up, guesses or verifies an email, and nothing writes to Attio;
`tools/ingest` banks the CSV (C2).

Nine ledger stations, one report:

    account   acct:<domain>          the file line resolves to an Attio company (+ its banked people)
    identity  acct:<domain>          the homepage, fetched once: the firm's own name and LinkedIn link (C8)
    linkedin  pull:<domain>:<key>    one row per active persona pull (`persona_pulls.active`, today M);
                                     when all answer empty (or there is no page), one repair
                                     and pull:<domain>:<key>:r (C9)
    website   site:<domain>          team pages (or one Exa search) read by the cheap model
    extract   xr:<domain>:<i>        each name the model read is literally on the page
    label     SourceRecord.ledger_id persona from the title (rules, model tail)
    merge     SourceRecord.ledger_id one person per group of source records
    cap       FoundPerson.ledger_id  at most 3 a level and 12 an account reach the CSV (cap.py)
    result    acct:<domain>          every source that applies ran -> the account is marked searched

`find_batch(...)` takes every outside effect as an argument (or builds it
from `--fixtures`), so tests run the whole thing offline.

`python3 -m tools.finder identity` (C9) runs only the first two stations
(free homepage fetches, no pulls, no Exa) plus, since 2026-10-08, the ICP
pre-check (`icp.py`: one cheap-model call per confirmed account whose
icp_status is blank; `--no-icp` skips it), and writes the name and
LinkedIn corrections and ICP verdicts to `<date>-<label>-identity.csv`.
"""
from __future__ import annotations

import argparse
import collections
import csv
import glob
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone

from ..ingest import report as report_mod
from ..ingest import site_emails as site_emails_mod
from ..ingest.attio import Attio
from ..ingest.ledger import Ledger, LedgerError
from . import accounts as accounts_mod
from . import cap as cap_mod
from . import http as http_mod
from . import icp as icp_mod
from . import identity as identity_mod
from . import merge as merge_mod
from . import persona as persona_mod
from . import pulls as pulls_mod
from . import teampage as teampage_mod
from .budget import Budget
from .config import load as load_config
from .http import Page
from .identity import Identity
from .models import Account, FoundPerson, SourceRecord, bare_domain, site_builder_host
from .reasons import FIND_FLAGS, FIND_REASONS, FIND_STAGES, ICP_FLAGS, ICP_REASONS

FIND_CSV_COLUMNS = ('first_name', 'last_name', 'full_name', 'job_title', 'linkedin',
                    'company_domain', 'company_name', 'persona', 'target_level', 'role_type',
                    'found_via', 'source_list')
# C1 as extended by C9: the first three columns unchanged and first; the
# rest carry the identity station's corrections for the ingest stamp (C10).
ACCOUNTS_CSV_COLUMNS = ('record_id', 'company_domain', 'people_found', 'attio_name', 'site_name',
                        'name_action', 'attio_linkedin', 'linkedin', 'linkedin_action')
# C9, plus (2026-10-08) how the account was confirmed and the ICP
# pre-check: Attio's icp_status as read, the verdict and the page phrase the
# model quoted (blank when it was not asked).
IDENTITY_CSV_COLUMNS = ('record_id', 'company_domain', 'attio_name', 'site_name', 'name_source',
                        'name_action', 'attio_linkedin', 'linkedin', 'linkedin_source',
                        'linkedin_action', 'detail', 'confirmed_by', 'attio_icp_status',
                        'icp_verdict', 'icp_evidence')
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
# A site where no page answered at all (`website:unreadable`, bug 14,
# 2026-10-09) is a failure too, not "no team page".
_FAILED_PULL = ('linkedin:actor_failed', 'linkedin:budget_exceeded')
_FAILED_SITE = ('website:budget_exceeded', 'website:model_unavailable',
                'website:model_error', 'website:exa_failed', 'website:unreadable')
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


def _people_source(accounts: list[Account], stage, *, clients: dict, config: dict,
                   budget: Budget, suffix: str = '', stats: dict | None = None):
    """The `linkedin` station's people source: the active Apify persona pulls
    (default), or treg's vendors when the run was started `--source treg`
    (`treg_people.py`, same contract). Nothing else in the run changes."""
    if clients.get('source') == 'treg':
        from . import treg_people
        return treg_people.run_pulls(accounts, stage, treg=clients.get('treg'), config=config,
                                     budget=budget, suffix=suffix, stats=stats)
    cache = clients.get('pulls_cache') or {}
    return pulls_mod.run_pulls(accounts, stage, apify=clients.get('apify'), config=config,
                               budget=budget, suffix=suffix, cache_dir=cache.get('dir'),
                               cache_sink=cache.get('entries'), label=cache.get('label', ''))


def _pull_keys(clients: dict, config: dict) -> tuple[str, ...]:
    """The pull rows the people source answers for each account: the active
    persona pulls (`pulls.active_keys`), or treg's own five rows. Every
    station after the pulls iterates these, never a fixed list."""
    if clients.get('source') == 'treg':
        from . import treg_people
        return treg_people.TREG_KEYS
    return pulls_mod.active_keys(config)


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


def _site_builder_rows(attio, pairs: list[tuple[dict, Account | None]]) -> list[dict]:
    """Bug 22 (2026-10-09): an account whose only domain is a site-builder
    page (`*.ueniweb.com`) stops `account:no_domain` and is never searched,
    but nothing marked it, so the planner kept picking it. When its Attio
    company is known (the file's record id, else the company Attio stores
    that host on, a read), it goes to the accounts CSV with people_found 0:
    the bank stamps it and the planner's accounts:nobody_found gate skips it.
    Any other text with no domain is a bad input line, never stamped. A
    company the batch also lists by a real domain is never written here:
    its own row (or its absence, when a source failed) decides the stamp."""
    rows: list[dict] = []
    taken = {account.record_id for _, account in pairs if account is not None}
    for ref, _account in pairs:
        if ref.get('domain'):
            continue
        host = next((h for h in map(site_builder_host, re.split(r'[\t,]', ref.get('raw') or ''))
                     if h), None)
        if host is None:
            continue
        record_id = ref.get('record_id')
        if not record_id:
            record = attio.resolve_by(accounts_mod.COMPANIES, 'domains', host)
            record_id = Attio.record_id(record) if record else None
        if record_id and record_id not in taken:
            taken.add(record_id)
            rows.append({'record_id': record_id, 'company_domain': host})
    return rows


def unread_history(directory: str) -> dict[str, set[str]]:
    """{domain: the days its homepage could not be read}, from the
    `identity.retry` lists of the finder's run reports in `directory` (find
    and identity both write one). The run history is the durable count:
    no Attio field holds it. A replay (`report.fixtures`) never counts; an
    unreadable file is skipped (a count, never a gate). Days, not runs: a
    try is a day with a failed read (`identity.UNREAD_TRIES`)."""
    out: dict[str, set[str]] = {}
    for path in glob.glob(os.path.join(directory, '*.json')):
        try:
            with open(path) as f:
                text = f.read()
            if '"retry"' not in text:
                continue
            doc = json.loads(text)
            body = doc.get('report') or {}
            if doc.get('tool') != 'finder' or body.get('fixtures'):
                continue
            day = str(doc.get('started') or '')[:10]
            for item in (body.get('identity') or {}).get('retry') or []:
                domain = bare_domain(item.get('domain'))
                if domain and day:
                    out.setdefault(domain, set()).add(day)
        except (OSError, ValueError, AttributeError, TypeError):
            continue
    return out


def _identity_station(stage, searched: list[Account], *, fetch, config: dict,
                      unread_before: dict[str, set[str]] | None = None, today: str = ''
                      ) -> tuple[dict[str, Identity], dict[str, tuple[Page, int]], list[Account],
                                 list[Account]]:
    """The homepage is fetched here, once, in a thread pool; the website
    reader reuses it. Flags say what the identity station would correct.
    When Attio has no company page and the homepage links exactly one, the
    pulls use it (`account.linkedin` is set to it). An account whose
    identity can't be confirmed (`unverified`) stops `identity:unverified`
    and is binned: no pulls, no spend (Luka, 2026-10-05). One whose
    homepage could not be read and that nothing else confirms (`retry`)
    stops `identity:homepage_unread`: no pulls, not binned, not marked
    searched, so it comes back in a later find (2026-10-08), on at most
    `identity.UNREAD_TRIES` days: on the last one (`unread_before`, the
    earlier days from `unread_history`, plus `today`) it is binned instead,
    stopping `identity:homepage_unread_cap` with name_action `unverified`,
    so the ingest stamp writes Unreachable as for any binned account.
    Returns ({domain: Identity}, {domain: fetch_home answer}, binned, retry)."""
    stage.arrive([a.ledger_id for a in searched])
    workers = max(1, min(config['team_pages']['max_concurrent'], len(searched) or 1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        homes = list(pool.map(lambda a: teampage_mod.fetch_home(a, fetch=fetch), searched))
    identities: dict[str, Identity] = {}
    binned: list[Account] = []
    retry: list[Account] = []
    for account, (home, _errors) in zip(searched, homes):
        ident = identity_mod.site_identity(account, home)
        identities[account.domain] = ident
        row = account.ledger_id
        if ident.name_action == 'unverified':
            shown = f"site: {ident.site_name}; " if ident.site_name else ''
            stage.stop(row, 'identity:unverified', detail=(shown + ident.detail)[:300])
            binned.append(account)
            continue
        if ident.name_action == 'retry':
            days = set((unread_before or {}).get(account.domain, ()))
            days |= {today} if today else set()
            tries, cap = max(1, len(days)), identity_mod.UNREAD_TRIES
            if tries >= cap:
                ident = replace(ident, name_action='unverified', detail=ident.detail.replace(
                    '; searched again later, not binned',
                    f"; not read on {tries} days ({', '.join(sorted(days))}): binned"))
                identities[account.domain] = ident
                stage.stop(row, 'identity:homepage_unread_cap', detail=ident.detail[:300])
                binned.append(account)
                continue
            ident = replace(ident, detail=f'{ident.detail} (try {tries} of {cap})')
            identities[account.domain] = ident
            stage.stop(row, 'identity:homepage_unread', detail=ident.detail[:300])
            retry.append(account)
            continue
        if ident.name_action == 'write':
            stage.flag(row, 'identity:name_fix', detail=f'{ident.attio_name} -> {ident.site_name}')
        if ident.linkedin_source == 'homepage':
            stage.flag(row, 'identity:linkedin_from_homepage', detail=ident.linkedin or '')
            account.linkedin = ident.linkedin
        stage.pass_on(row)
    return identities, {a.domain: home for a, home in zip(searched, homes)}, binned, retry


_REPAIR_ON = ('linkedin:empty', 'linkedin:no_company_linkedin')


def _needs_repair(status: dict[str, str], records: list[SourceRecord] = (),
                  keys: tuple[str, ...] = ()) -> bool:
    """Every pull (`keys`, the account's pull rows) answered empty, or none
    could run for want of a page.
    Bug 21 (2026-10-09): pulls that answered only with people whose current
    job is at another company (`company_match` False, the rows labelling
    then stops `label:different_company`) count as empty: a wrong company
    page answers with strangers, and the account read "nobody found"."""
    codes = {status.get(key) for key in keys or tuple(status)}
    if records and all(r.company_match is False for r in records) \
            and codes <= {'passed', 'linkedin:empty'}:
        return True
    return len(codes) == 1 and codes.pop() in _REPAIR_ON


def _repair_step(stage, searched: list[Account], identities: dict[str, Identity],
                 homes: dict[str, tuple[Page, int]], pull_status: dict, *, clients: dict,
                 config: dict, budget: Budget,
                 records: list[SourceRecord] = (),
                 site_people: dict[str, int] | None = None) -> list[SourceRecord]:
    """Repair on empty (C9): at most one repair per account per run, in the
    main thread, in input order. The homepage link first (free), else one
    Exa company search ($0.007, gated: no room in the budget = no search).
    A different page found -> the pulls run once more on it, ledgered
    `pull:<domain>:<key>:r`, and their status replaces the first set's for
    the result stage. Flags sit on the account's first pull row. Returns
    the second set's records.
    `site_people` (domain -> website records), when given, skips the repair
    for an account whose own website already gave people
    (`exa_repair.skip_when_site_found_people`, 2026-10-23)."""
    keys = _pull_keys(clients, config)
    repaired: list[Account] = []
    for account in searched:
        if not _needs_repair(pull_status.get(account.domain, {}),
                             [r for r in records if r.account.domain == account.domain], keys):
            continue
        if site_people and site_people.get(account.domain):
            stage.flag(pulls_mod.pull_row_id(account, keys[0]), 'linkedin:repair_skipped',
                       detail=f'website gave {site_people[account.domain]} people')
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
        row = pulls_mod.pull_row_id(account, keys[0])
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
    # The repaired page can list people the first pull already returned (the
    # second pull starts its own dedupe map): those go downstream once, or the
    # label stage sees a row twice and the whole account fails ("label: row
    # arrived twice", 13 reports over 8 accounts by 2026-10-16).
    first = {r.ledger_id for r in records}
    second, status = _people_source(repaired, stage, clients=clients, config=config,
                                    budget=budget, suffix=':r', stats=clients.get('treg_stats'))
    pull_status.update(status)
    fresh = [r for r in second if r.ledger_id not in first]
    repeats = collections.Counter(r.account.domain for r in second if r.ledger_id in first)
    for account in repaired:
        if repeats.get(account.domain):
            stage.flag(pulls_mod.pull_row_id(account, keys[0]), 'linkedin:duplicate_profile',
                       detail=f'{repeats[account.domain]} already returned by the first pull')
    return fresh


def _sources(account: Account, pull_status: dict, site_status: dict,
             keys: tuple[str, ...]) -> tuple[list[str], list[str]]:
    """(answered, failed) source names for one account. A source is answered
    when it ran and said who is (or is not) there, failed when it could not
    run; a pull that cannot apply to the account is in neither list."""
    answered: list[str] = []
    failed: list[str] = []
    for key in keys:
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
                    unanswered: dict[str, int], counts: dict[str, int],
                    keys: tuple[str, ...]) -> tuple[list[Account], list[dict], list[dict]]:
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
        answered, failed = _sources(account, pull_status, site_status, keys)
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
    """What the budget gate prices the active pulls of one account at."""
    pulls, unit = config['persona_pulls'], config['unit_cost_usd']
    return sum(pulls['expected_profiles'][key] * unit['persona_profile'] + unit['persona_pull_run']
               for key in pulls_mod.active_keys(config))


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
            f"The {len(pulls_mod.active_keys(config))} pull(s) alone are priced at "
            f"${_pulls_usd(config):.3f} an account: "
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
                        identities: dict[str, Identity], binned: list[Account],
                        site_builder: list[dict] = ()) -> None:
    """Every searched account, plus the binned ones with people_found blank
    (never searched for people) so the ingest stamp marks them, plus the
    site-builder accounts with people_found 0 (`_site_builder_rows`)."""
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
        for extra in site_builder:
            writer.writerow({c: {**extra, 'people_found': 0}.get(c, '')
                             for c in ACCOUNTS_CSV_COLUMNS})


def _write_pulls_cache(directory: str, run_id: str, label: str, entries: dict,
                       config: dict) -> dict:
    """This run's live single-run answers as `<run_id>-pulls.jsonl` (the
    repeat-search cache, `pulls.py`), written just before the report so the
    report stays the newest file of its label; the `.jsonl` suffix keeps it
    out of every `*-find-<slug>*.json` report glob. Paid data: written even
    when the ledger broke. A failed write costs only the saving."""
    out = {'path': None, 'entries': len(entries)}
    if not entries:
        return out
    try:
        out['path'] = pulls_mod.write_cache(
            pulls_mod.cache_path(directory, run_id), entries, label=label,
            ttl_days=pulls_mod.cache_ttl_days(config), written=_now_iso())
    except (OSError, TypeError, ValueError) as error:
        out['error'] = f'{type(error).__name__}: {str(error)[:200]}'
    return out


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
        # Homepage not read and nothing else confirmed it: not binned, not
        # searched, comes back in a later find (2026-10-08).
        'retry': [{'domain': i.domain, 'attio_name': i.attio_name, 'detail': i.detail}
                  for i in values if i.name_action == 'retry'],
        'confirmed_by': _count(i.confirmed_by or 'none' for i in values),
        'linkedin_changes': [{'domain': i.domain, 'old': i.attio_linkedin, 'new': i.linkedin,
                              'source': i.linkedin_source}
                             for i in values if i.linkedin_action == 'write'],
    }


def _account_stats(searched: list[Account], li: list[SourceRecord], web: list[SourceRecord],
                   people: list[FoundPerson], pull_status: dict, site_status: dict,
                   identities: dict[str, Identity],
                   found: list[FoundPerson] | None = None,
                   keys: tuple[str, ...] = ()) -> list[dict]:
    """Per account: pulls, pages, and `people_found` (merge's people, before
    the cap) next to `people_banked` (the people CSV rows, after it)."""
    stats = []
    for account in searched:
        d = account.domain
        mine_li = [r for r in li if r.account.domain == d]
        mine_people = [p for p in people if p.account.domain == d]
        mine_found = [p for p in (people if found is None else found) if p.account.domain == d]
        stats.append({
            'domain': d,
            'record_id': account.record_id,
            'identity': {k: v for k, v in vars(identities[d]).items() if k != 'domain'}
            if d in identities else None,
            'pulls': {key: {'status': pull_status.get(d, {}).get(key),
                            'people': sum(1 for r in mine_li if key in r.pulls)}
                      for key in keys},
            'website': site_status.get(d),
            'pages': sorted({r.page_url for r in web if r.account.domain == d and r.page_url}),
            'people_found': len(mine_found),
            'people_banked': len(mine_people),
            'by_persona': _count(p.persona for p in mine_people),
        })
    return stats


def _cap_summary(found: list[FoundPerson], kept: list[FoundPerson], cut_rows: list[dict],
                 per_level: int, per_account: int) -> dict:
    """The report's bank_cap block: the limits, found vs banked, the
    accounts the cap touched, and every person it cut (name, title,
    persona, level, the stop code)."""
    found_by, kept_by = _count(p.account.domain for p in found), _count(p.account.domain for p in kept)
    return {
        'per_level': per_level,
        'per_account': per_account,
        'found': len(found),
        'banked': len(kept),
        'cut': len(cut_rows),
        'by_reason': _count(r['reason'] for r in cut_rows),
        'accounts': [{'domain': d, 'found': n, 'banked': kept_by.get(d, 0)}
                     for d, n in found_by.items() if n != kept_by.get(d, 0)],
        'people': cut_rows,
    }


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
        # a `--source treg` run's people source (treg_people.py) only
        **({'treg_usd': round(by_kind['treg_people'], 4)} if 'treg_people' in by_kind else {}),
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
               clients: dict | None = None, source: str = 'linkedin') -> tuple[int, dict]:
    """Runs the nine stations and returns `(exit_code, report)`. Exit 2 is a
    usage error caught before any spend (label already used, bad or
    oversized accounts input); 1 is an unbalanced ledger or an unwritten
    report; 0 is a clean run."""
    started = _now_iso()
    throttled_before = http_mod.throttled()   # C2: the 429s this run's HTTP calls retried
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

    try:
        per_level, per_account = cap_mod.limits(cfg)
        keys = _pull_keys({'source': source}, cfg)
    except ValueError as error:
        print(f'[find] {error}', file=sys.stderr)
        return 2, {}

    budget = Budget(cfg['usd_per_run'], cfg['unit_cost_usd'])
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    for name in FIND_STAGES:
        ledger.stage(name)
    c = dict(_clients(clients, fixtures_dir, cfg))
    if source == 'treg':
        # the people source is treg's vendors (`treg_people.py`); its calls are
        # logged beside the run's CSVs, and capped by the run's own budget
        c['source'] = 'treg'
        c['treg_stats'] = {}
        if c.get('treg') is None and not fixtures_dir:
            from .treg import TregClient
            c['treg'] = TregClient.from_env(
                log_path=os.path.join(directory, f'{run_id}-treg-calls.jsonl'),
                cap_usd=cfg['usd_per_run'])
    model = c.get('model') if use_model else None
    # The repeat-search cache (pulls.py): read from the run's directory, and
    # this run's own live answers collected here, written before the report.
    c['pulls_cache'] = {'dir': directory, 'entries': {}, 'label': run_id}

    searched: list[Account] = []
    li: list[SourceRecord] = []
    web: list[SourceRecord] = []
    found: list[FoundPerson] = []
    people: list[FoundPerson] = []
    cut_rows: list[dict] = []
    pull_status: dict = {}
    site_status: dict = {}
    model_stats: dict = {}
    identities: dict[str, Identity] = {}
    complete: list[Account] = []
    binned: list[Account] = []
    site_builder: list[dict] = []
    incomplete: list[dict] = []
    partial: list[dict] = []
    ledger_errors: list[LedgerError] = []
    try:
        pairs = accounts_mod.load_for_find(c['attio'], refs)
        bank, bank_error = _load_bank(c['attio'], [a for _, a in pairs if a is not None])
        searched = _account_station(ledger.stage('account'), pairs, bank_error)
        site_builder = _site_builder_rows(c['attio'], pairs)
        identities, homes, binned, retry = _identity_station(
            ledger.stage('identity'), searched, fetch=c['fetch'], config=cfg,
            unread_before=unread_history(directory), today=date)
        searched = [a for a in searched if a not in binned and a not in retry]
        li, pull_status = _people_source(
            searched, ledger.stage('linkedin'), clients=c, config=cfg, budget=budget,
            stats=c.get('treg_stats'))
        site_first = (cfg.get('exa_repair') or {}).get('skip_when_site_found_people')
        if not site_first:
            li += _repair_step(ledger.stage('linkedin'), searched, identities, homes, pull_status,
                               clients=c, config=cfg, budget=budget, records=li)
        web, site_status = teampage_mod.read_team_pages(
            searched, ledger.stage('website'), ledger.stage('extract'),
            fetch=c['fetch'], exa_transport=c['exa_transport'], model=model, config=cfg,
            budget=budget, exa_key=c.get('exa_key'), use_model=use_model, homes=homes,
            exa_names={d: i.site_name for d, i in identities.items()
                       if i.name_action == 'write' and i.site_name})
        if site_first:
            # 2026-10-23 (context/process/19-exa-cost-trim.md): team pages run
            # first, so the repair skips accounts the website already covered.
            li += _repair_step(ledger.stage('linkedin'), searched, identities, homes, pull_status,
                               clients=c, config=cfg, budget=budget, records=li,
                               site_people=collections.Counter(r.account.domain for r in web))
        labelled = persona_mod.label_records(
            li + web, ledger.stage('label'), model=model, budget=budget, config=cfg,
            model_stats=model_stats,
            account_texts={a.domain: identity_mod.label_account_text(a, identities.get(a.domain))
                           for a in searched})
        found = merge_mod.merge_people(labelled, ledger.stage('merge'),
                                       account_order=[a.domain for a in searched], bank=bank)
        people, cut_rows = cap_mod.cap_people(found, ledger.stage('cap'), per_level=per_level,
                                              per_account=per_account)
        complete, incomplete, partial = _result_station(
            ledger.stage('result'), searched, pull_status, site_status,
            model_stats.get('unanswered', {}), _count(p.account.domain for p in people), keys)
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
        _write_accounts_csv(accounts_path, complete, counts, identities, binned, site_builder)
        site_facts = site_emails_mod.facts_for(people, run_id=f'{run_id}-site-email', found_at=date)
        if site_facts['facts']:
            site_emails_mod.write(site_emails_mod.facts_path(people_path), site_facts)

    extract_calls = sum(1 for s in site_status.values()
                        if s in ('passed', 'website:no_people', 'website:model_error'))
    extra = {
        'people_csv': people_path if not ledger_errors else None,
        'accounts_csv': accounts_path if not ledger_errors else None,
        # C1 has no email columns: a team page's printed address rides in
        # an R1-shaped facts file beside the people CSV (ingest reads it)
        'site_email_facts': (site_emails_mod.facts_path(people_path)
                             if not ledger_errors and any(p.email for p in people) else None),
        'site_emails': sum(1 for p in people if p.email),
        'source_list': source_list,
        'budget': budget.to_dict(),
        'model': {'used': model is not None, 'label': model_stats,
                  'extract_calls': extract_calls},
        'accounts': _account_stats(searched, li, web, people, pull_status, site_status,
                                   identities, found, keys),
        'pulls_active': list(keys),
        'bank_cap': _cap_summary(found, people, cut_rows, per_level, per_account),
        'identity': _identity_summary(identities),
        'persona_counts': _count(p.persona for p in people),
        'found_via_counts': _count(p.found_via for p in people),
        'incomplete_accounts': incomplete,
        'partial_accounts': partial,
        'budget_skipped': skips,
        # A replay's unread homepages are never counted as tries (unread_history).
        'fixtures': fixtures_dir,
        # C2 (2026-10-16): {vendor: 429s retried and recovered from}, absent
        # = 0: the http.py hosts (Exa) and the Apify client's own count.
        'throttled': {**http_mod.throttled_since(throttled_before),
                      **getattr(c.get('apify'), 'throttle_report', dict)()},
    }
    if source == 'treg':
        extra['source'] = 'treg'
        extra['treg_accounts'] = c.get('treg_stats') or {}
        extra['treg_calls'] = c['treg'].summary() if c.get('treg') is not None else None
    # last before the report: nothing else can fail between the two writes
    extra['pulls_cache'] = _write_pulls_cache(directory, run_id, label,
                                              c['pulls_cache']['entries'], cfg)
    report_path, report = report_mod.write_report(
        tool='finder', label=label, ledger=ledger, started=started, ended=_now_iso(),
        cost=_cost(budget, len(searched), len(people)), applied=False, extra=extra,
        directory=directory, ledger_errors=ledger_errors or None)

    print(ledger.render())
    warning = _budget_warning(skips, cfg)
    if warning:
        print(warning, file=sys.stderr)
    if cut_rows:
        print(f'[find] bank cap: {len(found)} found, {len(people)} banked, {len(cut_rows)} cut '
              f'(max {per_level} a level, {per_account} an account; listed in the report\'s '
              f'bank_cap.people)', file=sys.stderr)
    if not ledger_errors:
        print(f'[find] {len(people)} people; {len(complete)} account(s) marked searched, '
              f'{len(incomplete)} not (a source could not run: their people are in the '
              f'people CSV and still get banked, the account comes back in a later find); '
              f'{len(partial)} with persona-model rows unanswered: {people_path}',
              file=sys.stderr)
    balanced = ledger.balanced() and not ledger_errors
    return (0 if balanced and report_path is not None else 1), report


# ------------------------------------------------- the identity command (C9)


def _icp_name(account: Account, ident: Identity) -> str:
    """The name the ICP model reads: the site's own name when it is being
    written, else the Attio name, else whatever the site calls itself."""
    if ident.name_action == 'write' and ident.site_name:
        return ident.site_name
    return ident.attio_name or ident.site_name or account.domain


def _icp_station(stage, accounts: list[Account], identities: dict[str, Identity],
                 homes: dict[str, tuple[Page, int]], *, model, budget: Budget, recheck: bool,
                 config: dict) -> dict[str, icp_mod.Verdict]:
    """The ICP pre-check (2026-10-08) over the accounts that passed identity.
    Only an account whose Attio icp_status is blank is asked (every account
    with `recheck`, for measuring; never written for a set one). Calls run
    in a thread pool, gated in chunks against the run's cap; every ledger
    write happens here in input order. An out verdict stops the account;
    everything else passes with a flag saying what happened (fail closed:
    no answer is never an out). Returns {domain: Verdict}."""
    stage.arrive([a.ledger_id for a in accounts])
    icp_cfg = config['icp']
    verdicts: dict[str, icp_mod.Verdict] = {}
    ask: list[Account] = []
    for account in accounts:
        home = homes[account.domain][0]
        if account.icp_status and not recheck:
            verdicts[account.domain] = icp_mod.Verdict('', '', f'icp_status {account.icp_status}',
                                                       None)
        elif not icp_mod.page_text(home, max_chars=icp_cfg['max_chars']).strip():
            verdicts[account.domain] = icp_mod.Verdict('', '', 'no text on the homepage', None)
        elif model is None or not model.available():
            verdicts[account.domain] = icp_mod.Verdict('', '', 'no model (OPENROUTER_API_KEY)',
                                                       None)
        else:
            ask.append(account)

    def one(account: Account) -> icp_mod.Verdict:
        return icp_mod.check(_icp_name(account, identities[account.domain]), account.domain,
                             homes[account.domain][0], model=model,
                             max_chars=icp_cfg['max_chars'])

    pending = list(ask)
    workers = max(1, min(icp_cfg['max_concurrent'], len(pending) or 1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while pending:
            chunk: list[Account] = []
            while (pending and len(chunk) < workers
                   and not budget.would_exceed('llm_icp', len(chunk) + 1)):
                chunk.append(pending.pop(0))
            if not chunk:
                break
            for account, verdict in zip(chunk, pool.map(one, chunk)):
                verdicts[account.domain] = verdict
                if verdict.usd is not None:
                    budget.charge('llm_icp', usd=verdict.usd)
                elif verdict.verdict:            # answered, no cost reported: the estimate
                    budget.charge('llm_icp')
    for account in pending:
        verdicts[account.domain] = icp_mod.Verdict(
            '', '', f'budget: the ${budget.cap_usd:.2f} cap is spent', None)

    for account in accounts:
        row, verdict = account.ledger_id, verdicts[account.domain]
        if account.icp_status:
            stage.flag(row, 'icp:status_set', detail=account.icp_status)
        if verdict.verdict in icp_mod.OUT:
            stage.stop(row, f'icp:{verdict.verdict}', detail=verdict.detail[:300])
            continue
        if verdict.verdict == 'in_icp':
            stage.flag(row, 'icp:in_icp', detail=verdict.detail[:300])
        elif verdict.verdict == 'unclear':
            stage.flag(row, 'icp:unclear', detail=verdict.detail[:300])
        elif _not_asked(verdict.detail) == 'no text':
            stage.flag(row, 'icp:no_text', detail=verdict.detail)
        elif not account.icp_status or recheck:
            stage.flag(row, 'icp:not_checked', detail=verdict.detail[:300])
        stage.pass_on(row)
    return verdicts


def _not_asked(detail: str) -> str:
    """Why an account has no verdict, as a short count key."""
    for prefix, key in (('icp_status', 'icp_status set'), ('no text', 'no text'),
                        ('no model', 'no model'), ('model error', 'model error'),
                        ('budget', 'budget')):
        if detail.startswith(prefix):
            return key
    return 'other'


def _icp_summary(verdicts: dict[str, icp_mod.Verdict], budget: Budget | None) -> dict:
    """The report's icp block: verdict counts, what was not asked and why,
    every out account with its quote, and the spend."""
    from ..ingest import llm
    asked = {d: v for d, v in verdicts.items() if v.verdict}
    return {
        'model': llm.model_name(),
        'asked': len(asked),
        'verdicts': _count(v.verdict for v in asked.values()),
        'not_asked': _count(_not_asked(v.detail) for v in verdicts.values() if not v.verdict),
        'out': [{'domain': d, 'verdict': v.verdict, 'evidence': v.evidence}
                for d, v in asked.items() if v.verdict in icp_mod.OUT],
        'usd': round(budget.spent_usd, 6) if budget else 0.0,
        'cap_usd': budget.cap_usd if budget else None,
    }


def identity_batch(*, accounts_file: str | None = None, account_domain: str | None = None,
                   label: str, fixtures_dir: str | None = None,
                   runs_directory: str | None = None, clients: dict | None = None,
                   icp: bool = True, icp_recheck: bool = False,
                   icp_cap_usd: float | None = None) -> tuple[int, dict]:
    """`python3 -m tools.finder identity`: the account and identity stations,
    then the ICP pre-check. Attio reads and one homepage fetch per account
    (free); no pulls, no Exa, so no LinkedIn repair. The ICP pre-check is
    one cheap-model call per account that passed identity and whose Attio
    icp_status is blank (about $0.0002 each, capped by `icp.cap_usd`);
    `icp=False` (`--no-icp`) skips it and the command spends nothing.
    Writes `<date>-<label>-identity.csv` (IDENTITY_CSV_COLUMNS, every
    account that resolved) and the ledgered report, and prints the name
    changes and out verdicts it found. Nothing is written to Attio:
    `python3 -m tools.ingest.run identity` does that (C10, and the ICP
    verdict for blank accounts). No 25-account cap: it spends next to
    nothing. Exit codes as `find_batch`."""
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
        if icp:
            from .model import OpenRouterModel
            clients['model'] = OpenRouterModel()
    c = _clients(clients, fixtures_dir, cfg)
    ledger = Ledger('finder', {**FIND_REASONS, **ICP_REASONS}, {**FIND_FLAGS, **ICP_FLAGS})
    budget = Budget(cfg['icp']['cap_usd'] if icp_cap_usd is None else icp_cap_usd,
                    cfg['unit_cost_usd']) if icp else None
    searched: list[Account] = []
    identities: dict[str, Identity] = {}
    verdicts: dict[str, icp_mod.Verdict] = {}
    ledger_errors: list[LedgerError] = []
    try:
        pairs = accounts_mod.load_for_find(c['attio'], refs)
        searched = _account_station(ledger.stage('account'), pairs)
        identities, homes, binned, retry = _identity_station(
            ledger.stage('identity'), searched, fetch=c['fetch'], config=cfg,
            unread_before=unread_history(directory), today=date)
        if icp:
            confirmed = [a for a in searched if a not in binned and a not in retry]
            verdicts = _icp_station(ledger.stage('icp'), confirmed, identities, homes,
                                    model=c.get('model'), budget=budget, recheck=icp_recheck,
                                    config=cfg)
    except LedgerError as error:
        ledger_errors.append(error)

    if not ledger_errors:
        os.makedirs(directory, exist_ok=True)
        with open(csv_path, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=IDENTITY_CSV_COLUMNS)
            writer.writeheader()
            for account in searched:
                row = _identity_row(account, identities[account.domain], IDENTITY_CSV_COLUMNS)
                verdict = verdicts.get(account.domain)
                row.update({'attio_icp_status': account.icp_status or '',
                            'icp_verdict': verdict.verdict if verdict else '',
                            'icp_evidence': verdict.evidence if verdict else ''})
                writer.writerow(row)
    summary = _identity_summary(identities)
    extra = {'identity_csv': csv_path if not ledger_errors else None, 'identity': summary,
             'fixtures': fixtures_dir}
    if icp:
        extra['icp'] = _icp_summary(verdicts, budget)
    usd = round(budget.spent_usd, 6) if budget else 0.0
    report_path, report = report_mod.write_report(
        tool='finder', label=label, ledger=ledger, started=started, ended=_now_iso(),
        cost={'total_usd': usd, 'llm_usd': usd, 'accounts': len(searched)}, applied=False,
        extra=extra, directory=directory, ledger_errors=ledger_errors or None)

    print(ledger.render())
    print(f"[identity] names: {summary['name_actions']}; linkedin: {summary['linkedin_actions']}")
    for change in summary['name_changes']:
        print(f"[identity] name  {change['domain']}: {change['old']!r} -> {change['new']!r} "
              f"({change['source']})")
    for change in summary['linkedin_changes']:
        print(f"[identity] linkedin  {change['domain']}: {change['old'] or 'none'} -> "
              f"{change['new']}")
    for item in summary['retry']:
        print(f"[identity] retry  {item['domain']}: {item['detail']}")
    if icp:
        block = extra['icp']
        print(f"[identity] icp: {block['verdicts']} asked {block['asked']}, not asked "
              f"{block['not_asked']}; ${block['usd']:.4f} of ${block['cap_usd']:.2f}")
        for item in block['out']:
            print(f"[identity] icp  {item['domain']}: {item['verdict']} \"{item['evidence']}\"")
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
    parser.add_argument('--source', choices=('linkedin', 'treg'), default='linkedin',
                        help="the linkedin station's people source: the Apify persona pulls "
                             "(default) or treg's vendors (treg_people.py; needs TREG_TOKEN)")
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
                        help='replay mode: Attio, pages and the model answer from this directory')
    parser.add_argument('--no-icp', action='store_true', dest='no_icp',
                        help='skip the ICP pre-check: no model call, the command spends nothing')
    parser.add_argument('--icp-recheck', action='store_true', dest='icp_recheck',
                        help='ask the ICP model even when Attio already holds an icp_status '
                             '(for measuring; the apply path writes blank accounts only)')
    parser.add_argument('--icp-cap-usd', type=float, default=None, dest='icp_cap_usd',
                        help="override config.json's icp.cap_usd for this run")
    parser.add_argument('--runs-dir', default=None, dest='runs_dir', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    exit_code, _report = identity_batch(
        accounts_file=args.accounts_file, account_domain=args.account, label=args.label,
        fixtures_dir=args.fixtures, runs_directory=args.runs_dir, icp=not args.no_icp,
        icp_recheck=args.icp_recheck, icp_cap_usd=args.icp_cap_usd)
    return exit_code


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    exit_code, _report = find_batch(
        accounts_file=args.accounts_file, account_domain=args.account, label=args.label,
        cap_usd=args.cap_usd, fixtures_dir=args.fixtures, runs_directory=args.runs_dir,
        use_model=not args.no_model, source=args.source)
    return exit_code


if __name__ == '__main__':
    sys.exit(main())
