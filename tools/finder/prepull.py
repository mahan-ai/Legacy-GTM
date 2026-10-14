"""
`python3 -m tools.finder prepull --list <find.txt> --label L [--cap-usd N]` —
a round's people search, batched (Luka, 2026-10-14;
`context/research/cost-reduction-2026-10-14.md` section 2).

Why: every persona pull is its own Apify run and every run pays a $0.02
start fee, 80% of round cursor-oct14a's $12.38 people search (192 of its
510 runs returned nobody and paid anyway). The actor's `all_at_once` mode
searches up to 10 company pages in one run for one fee: probe run
KzLvTtTmiAMs1mcum, 5 pages, $0.07 against $0.165 singly. So find.sh runs
this first, over the same list, and the per-account finders read what it
found instead of paying for those pulls again (`pulls.run_pulls`).

What it does, read only everywhere but its two files:
1. reads the list (`<batch label> <domain>` a line) and looks each account
   up in Attio (`accounts.load_for_find`, a dry-run client): its company
   `linkedin` value, the page the finder's pulls use first;
2. for each pull in `persona_pulls.batch.keys` that is also active
   (`persona_pulls.active`; none left exits 2 before any spend; never A: its
   5-a-company cap is the only cap that binds, and a batch has no
   per-company cap) runs
   the actor over chunks of up to `chunk` pages (`pulls.batched_input`),
   each run started with `maxTotalChargeUsd` at its worst case;
3. reads each run's log (a GET): a page whose slug was "not found" is
   dropped and that run is done once more without it;
4. learns each page's LinkedIn company id from every run of the round
   (`pulls.learn_ids`: the Bridge Homes CEO the E run lists under "GOAL
   Property Services" is claimed by the id Bridge's leasing manager carries
   in the L run), attributes every item to a page (`pulls.attribute`) and
   writes `runs/<date>-<label>-pulls.jsonl`: an entry per (page, pull,
   filters) with the page's items, the run id, fetched_at and the page's
   share of the run's real cost (its items' profiles, plus the start fee
   split evenly over the run's pages), for reading only.

Fails safe: a page that gets no entry is simply searched singly by its
finder, as before batching. No entry is written for a run that is not
SUCCEEDED, charged no start fee, named an unknown not-found slug, returned
its whole total maxItems, reached its ceiling, or returned an item nobody
can claim (`prepull:unattributed`: that item may be one page's executive,
and an entry would tell its finder the pull was empty); nor for a page that
no item of any batched pull was attributed to (a dropped or unknown page),
a numeric company page, or a page that would be alone in its run (no
saving, only the risk of paying twice). Chunks are as even as possible (21
pages: 7 + 7 + 7). Any failure of this command leaves the round exactly as
it was.

The money: this report carries the whole bill. `cost.total_usd` (and
`apify_usd`) = `billed_usd`, what Apify billed for every batched run; a
finder answered from the cache charges nothing (`pulls.run_pulls`), so a
page two domains share, a retry, a relaunch, an entry nobody read, or the
other batch system reading the same file never counts a dollar twice or
drops one. `allocated_usd` is the shares written into the cache, for
reading. A round's spend is its finder reports plus this one
(`round_report.spend`). `--cap-usd` defaults to the sum of every first
run's worst case: never more than the same pulls could cost singly, less
their fees.

Off by default (`persona_pulls.batch.enabled` false): exits 0, writes
nothing, calls nothing.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import traceback
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import unquote

from ..ingest import report as report_mod
from ..ingest.ledger import Ledger, LedgerError
from . import accounts as accounts_mod
from . import pulls as pulls_mod
from .apify import BASE, MIN_CEILING_USD
from .budget import Budget
from .config import load as load_config
from .models import ApifyRun, bare_domain
from .reasons import PREPULL_FLAGS, PREPULL_REASONS

STAGE = 'prepull'
# The vendor readme: past 10 companies a run, LinkedIn search "will miss
# some profiles".
ACTOR_MAX_COMPANIES = 10
# Runs at once. The account allows 40 (batch.py's check); 20 leaves room for
# anything else running.
MAX_CONCURRENT = 20
ATTIO_WORKERS = 8
# Read off two bad-slug runs' logs (2026-10-13 rpm-group, coldwell-banker-...):
#   "error": "Company or school not found by slug: rpm-group. Please check the URL."
_NOT_FOUND = re.compile(r'not found by slug:\s*(.+?)\.\s+Please check', re.IGNORECASE)


def _iso(when: datetime) -> str:
    return when.strftime('%Y-%m-%dT%H:%M:%SZ')


def _slugify(label: str) -> str:
    # Same rule as tools/ingest/report.py, so the cache and the report share a stem.
    return re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-') or 'run'


def read_list(path: str) -> list[str]:
    """The domains of find.sh's list, in order, once each: the last field of
    each line ('<batch label> <domain>'). Raises ValueError when the file
    cannot be read or names no domain."""
    try:
        with open(path) as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError) as error:
        raise ValueError(f'cannot read {path}: {error}') from None
    domains = [bare_domain(line.split()[-1]) for line in lines
               if line.split() and not line.lstrip().startswith('#')]
    out = list(dict.fromkeys(d for d in domains if d))
    if not out:
        raise ValueError(f'{path} lists no accounts')
    return out


def read_apify_log(run_id: str | None) -> str | None:
    """A run's log, one read-only GET (`/actor-runs/<id>/log`, plain text).
    None when it cannot be read: no slug is then known to be bad, and the
    other guards still stand. The token is never printed."""
    token = os.environ.get('APIFY_TOKEN')
    if not token or not run_id:
        return None
    req = urllib.request.Request(f'{BASE}/actor-runs/{run_id}/log',
                                 headers={'Authorization': f'Bearer {token}'})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.read().decode('utf-8', 'replace')
    except Exception:  # noqa: BLE001 — an unread log is no evidence either way
        return None


def not_found_slugs(log: str | None) -> tuple[set[str], bool]:
    """(the slugs the log says were not found, whether a not-found line
    named no slug this parser can read)."""
    found: set[str] = set()
    unnamed = False
    for line in (log or '').splitlines():
        if 'not found by slug' not in line.casefold():
            continue
        match = _NOT_FOUND.search(line)
        if match:
            found.add(unquote(match.group(1)).strip().casefold())
        else:
            unnamed = True
    return found, unnamed


def _tail(company: str) -> str:
    return company.rsplit('/', 1)[-1]


def _worst_usd(payload: dict, unit: dict) -> float:
    """The most a run can bill: its start fee plus every profile it may return."""
    return round(unit['persona_pull_run'] + payload['maxItems'] * unit['persona_profile'], 6)


def _billed(run: ApifyRun, unit: dict) -> float:
    """What Apify billed (`apify.run_actor` waits for the charges); only when
    it reported nothing, the floor at the actor's prices ($0 for a run that
    was never created, `ApifyRun.billed_or`)."""
    items = [i for i in run.items or [] if isinstance(i, dict)]
    started = (run.events or {}).get('actor-start') or (1 if items else 0)
    return float(run.billed_or(round(started * unit['persona_pull_run']
                                     + len(items) * unit['persona_profile'], 6)))


def _real_clients() -> dict:
    """Attio as a dry-run client (reads only), the live Apify client, and
    the log reader."""
    from ..ingest.attio import Attio
    from .apify import ApifyClient
    return {'attio': Attio(dry_run=True), 'apify': ApifyClient(), 'read_log': read_apify_log}


def _cache_path(directory: str, date: str, label: str) -> str:
    stem = f'{date}-{_slugify(label)}'
    path, n = os.path.join(directory, f'{stem}{pulls_mod.CACHE_SUFFIX}'), 2
    while os.path.exists(path):
        path = os.path.join(directory, f'{stem}-{n}{pulls_mod.CACHE_SUFFIX}')
        n += 1
    return path


# ------------------------------------------------------------------ the run


def prepull(*, list_path: str, label: str, cap_usd: float | None = None,
            clients: dict | None = None, runs_directory: str | None = None,
            now: datetime | None = None) -> tuple[int, dict]:
    """Runs the batched pulls and returns `(exit_code, report)`: 0 a clean
    run (whatever the guards stopped), 2 a usage error before any spend
    (an unreadable list, a missing key), 1 an unbalanced ledger or an
    unwritten report. With batching off: 0 and nothing done."""
    cfg = load_config()
    pulls_cfg = cfg['persona_pulls']
    batch = pulls_cfg.get('batch') or {}
    if not batch.get('enabled'):
        print('[prepull] persona_pulls.batch.enabled is false: nothing run, nothing written; '
              'the finder searches every account singly', file=sys.stderr)
        return 0, {}
    try:
        domains = read_list(list_path)
    except ValueError as error:
        print(f'[prepull] {error}', file=sys.stderr)
        return 2, {}
    if clients is None:
        try:
            clients = _real_clients()
        except Exception as error:  # noqa: BLE001 — a missing key is a usage error
            print(f'[prepull] {type(error).__name__}: {error}', file=sys.stderr)
            return 2, {}

    clock = now or datetime.now(timezone.utc)
    started = _iso(clock)
    directory = runs_directory if runs_directory is not None else report_mod.runs_dir('finder')
    unit = cfg['unit_cost_usd']
    # Only the pulls `find` runs (`persona_pulls.active`): an entry for any
    # other key is paid for and never read (since 2026-10-14 only M is on).
    try:
        active = pulls_mod.active_keys(cfg)
    except ValueError as error:
        print(f'[prepull] {error}', file=sys.stderr)
        return 2, {}
    keys = list(dict.fromkeys(k for k in batch.get('keys') or []
                              if k in pulls_cfg['pulls'] and k != 'A' and k in active))
    if not keys:
        print(f"[prepull] persona_pulls.batch.keys {list(batch.get('keys') or [])!r} names no "
              f"active pull (persona_pulls.active {list(active)!r}, A never batches): nothing "
              f"run; batched entries for those pulls would never be read", file=sys.stderr)
        return 2, {}
    chunk = max(1, min(int(batch.get('chunk') or ACTOR_MAX_COMPANIES), ACTOR_MAX_COMPANIES))
    ttl_days = float(batch.get('ttl_days', 3))
    apify, read_log = clients['apify'], clients.get('read_log') or (lambda run_id: None)
    ledger = Ledger('finder', PREPULL_REASONS, PREPULL_FLAGS)
    stage = ledger.stage(STAGE)
    ledger_errors: list[LedgerError] = []
    budget = Budget(0.0, unit)
    runs: list[dict] = []
    entries: dict[str, dict] = {}
    cache_path = None
    crash = None
    try:
        stage.arrive([f'pull:{d}:{k}' for d in domains for k in keys])
        pages, page_of = _pages(stage, domains, keys, clients['attio'])
        existing = pulls_mod.load_cache(directory, ttl_days=ttl_days, now=clock)
        outcome: dict[tuple[str, str], tuple] = {}
        for company in pages:
            for key in keys:
                entry_id = pulls_mod.cache_entry_id(company, key, pulls_mod.filter_hash(key, cfg))
                if entry_id in existing:
                    outcome[(company, key)] = ('stop', 'prepull:already_cached',
                                               f"run {existing[entry_id].get('run_id')}")
        runs = _plan(pages, keys, chunk, cfg, outcome)
        budget.cap_usd = (cap_usd if cap_usd is not None
                          else round(sum(r['worst_usd'] for r in runs), 6))
        _execute(runs, apify, read_log, budget, pulls_cfg, outcome)
        reruns = _reruns(runs, pages, cfg, outcome)
        runs += reruns
        _execute(reruns, apify, read_log, budget, pulls_cfg, outcome)
        fetched = _iso(now or datetime.now(timezone.utc))
        entries = _decide(runs, pages, keys, cfg, existing, outcome, fetched)
        _settle_rows(stage, domains, keys, page_of, outcome)
    except LedgerError as error:
        ledger_errors.append(error)
    except Exception as error:  # noqa: BLE001 — money may be spent: the report must survive
        crash = f'{type(error).__name__}: {str(error)[:300]}'
        traceback.print_exc()

    if entries and not ledger_errors and crash is None:
        os.makedirs(directory, exist_ok=True)
        # Written aside then renamed (`pulls.write_cache`): a finder of the
        # other batch system globbing *-pulls.jsonl at this moment never
        # reads half a file, and a failed write leaves no aside file behind.
        cache_path = pulls_mod.write_cache(
            _cache_path(directory, started[:10], label), entries, label=label,
            ttl_days=ttl_days, written=_iso(now or datetime.now(timezone.utc)))

    billed = round(sum(r['billed_usd'] for r in runs), 6)
    allocated = round(sum(e['usd'] for e in entries.values()), 6) if cache_path else 0.0
    guards: dict[str, int] = {}
    for stopped in stage.to_dict()['stopped']:
        guards[stopped['reason']] = guards.get(stopped['reason'], 0) + 1
    extra = {
        'list': list_path,
        'cache': cache_path,
        'keys': keys, 'chunk': chunk, 'ttl_days': ttl_days,
        'accounts': len(domains),
        'entries': len(entries) if cache_path else 0,
        'guards': dict(sorted(guards.items())),
        'unattributed_items': sum(r.get('unattributed', 0) for r in runs),
        'over_cap_items': sum(r.get('over_cap', 0) for r in runs),
        'logs_unread': sum(1 for r in runs if r.get('log_read') is False),
        'budget': budget.to_dict(),
        'runs': [{k: v for k, v in r.items() if k not in ('input', 'run', 'sets')} for r in runs],
        'error': crash,
    }
    cost = {'apify_usd': billed, 'total_usd': billed, 'billed_usd': billed, 'allocated_usd': allocated,
            'runs': sum(1 for r in runs if r.get('run') is not None), 'accounts': len(domains),
            'people': 0}
    report_path, report = report_mod.write_report(
        tool='finder', label=label, ledger=ledger, started=started,
        ended=_iso(datetime.now(timezone.utc)), cost=cost, applied=False, extra=extra,
        directory=directory, ledger_errors=ledger_errors or None)

    print(ledger.render())
    print(f"[prepull] {cost['runs']} batched run(s), billed ${billed:.4f}, all on this report; "
          f"{extra['entries']} cache entr{'y' if extra['entries'] == 1 else 'ies'} "
          f"(${allocated:.4f} of it, never charged again); guards {extra['guards']}; "
          f"{extra['unattributed_items']} item(s) nobody could claim: {cache_path or 'no cache'}",
          file=sys.stderr)
    balanced = ledger.balanced() and not ledger_errors and crash is None
    return (0 if balanced and report_path is not None else 1), report


def _pages(stage, domains: list[str], keys: list[str], attio) -> tuple[dict, dict]:
    """{company key: {url, names, domains}} for every account that can be
    batched, and {domain: company key}; every other account's rows stop
    here with the reason. Attio reads only, a few at a time."""
    def look(domain: str):
        try:
            pairs = accounts_mod.load_for_find(attio, [{'domain': domain, 'record_id': None}])
            return pairs[0][1], None
        except Exception as error:  # noqa: BLE001 — one failed read stops one account
            return None, f'{type(error).__name__}: {str(error)[:160]}'

    with ThreadPoolExecutor(max_workers=max(1, min(ATTIO_WORKERS, len(domains)))) as pool:
        found = list(pool.map(look, domains))
    pages: dict[str, dict] = {}
    page_of: dict[str, str] = {}
    for domain, (account, error) in zip(domains, found):
        reason, detail = None, ''
        if error is not None:
            reason, detail = 'prepull:attio_read_failed', error
        elif account is None:
            reason = 'prepull:not_in_attio'
        elif pulls_mod.company_key(account.linkedin) is None:
            reason, detail = 'prepull:no_company_linkedin', account.linkedin or ''
        elif pulls_mod.is_numeric_company(account.linkedin):
            reason, detail = 'prepull:numeric_company_id', account.linkedin
        if reason:
            for key in keys:
                stage.stop(f'pull:{domain}:{key}', reason, detail=detail)
            continue
        company = pulls_mod.company_key(account.linkedin)
        page = pages.setdefault(company, {'url': account.linkedin, 'names': [], 'domains': []})
        page['names'].append(account.name)
        page['domains'].append(domain)
        page_of[domain] = company
    return pages, page_of


def _chunks(todo: list[str], size: int) -> list[list[str]]:
    """At most `size` a chunk, as even as possible: 21 pages are 7 + 7 + 7,
    never 10 + 10 + 1."""
    if not todo:
        return []
    n = -(-len(todo) // size)
    base, extra = divmod(len(todo), n)
    out, i = [], 0
    for j in range(n):
        k = base + (1 if j < extra else 0)
        out.append(todo[i:i + k])
        i += k
    return out


def _single_page(company: str, key: str, outcome: dict) -> None:
    # One page a run saves nothing, and a guard tripping on it would make
    # its finder pay again: the finder runs it singly instead.
    outcome[(company, key)] = ('stop', 'prepull:single_page', 'the only page of its run')


def _plan(pages: dict, keys: list[str], chunk: int, cfg: dict, outcome: dict) -> list[dict]:
    """The first runs: per pull, the pages it still needs, `chunk` a run."""
    out: list[dict] = []
    for key in keys:
        for companies in _chunks([c for c in pages if (c, key) not in outcome], chunk):
            if len(companies) == 1:
                _single_page(companies[0], key, outcome)
                continue
            out.append(_run_plan(key, companies, pages, cfg, rerun=False))
    return out


def _run_plan(key: str, companies: list[str], pages: dict, cfg: dict, *, rerun: bool) -> dict:
    payload = pulls_mod.batched_input([pages[c]['url'] for c in companies], key, cfg)
    return {'key': key, 'companies': companies, 'input': payload, 'rerun': rerun,
            'worst_usd': _worst_usd(payload, cfg['unit_cost_usd']), 'run': None, 'billed_usd': 0.0}


def _execute(plans: list[dict], apify, read_log, budget: Budget, pulls_cfg: dict,
             outcome: dict) -> None:
    """Gate each run on its worst case against what is left of the budget,
    run the ones that fit at once, read their logs, charge what was billed.
    A run's ceiling is its own worst case: it can never bill more than
    the same pulls run singly would, less their start fees."""
    todo = []
    reserved = 0.0
    for plan in plans:
        if budget.spent_usd + reserved + plan['worst_usd'] > budget.cap_usd + 1e-9:
            plan['guard'] = 'prepull:budget_exceeded'
            for company in plan['companies']:
                outcome[(company, plan['key'])] = (
                    'stop', 'prepull:budget_exceeded',
                    f"worst ${plan['worst_usd']:.4f} > ${budget.cap_usd - budget.spent_usd:.4f} left")
            continue
        reserved += plan['worst_usd']
        todo.append(plan)
    ceiling = bool(getattr(apify, 'takes_max_charge', False))

    def launch(plan: dict) -> tuple[ApifyRun, str | None]:
        kwargs = {'max_charge_usd': max(MIN_CEILING_USD, plan['worst_usd'])} if ceiling else {}
        try:
            run = apify.run_actor(pulls_cfg['actor'], plan['input'],
                                  timeout_s=pulls_cfg['timeout_s'], **kwargs)
        except Exception as error:  # noqa: BLE001 — a transport failure is a failed run
            run = ApifyRun(actor=pulls_cfg['actor'], status='ERROR', items=[], usd=0.0,
                           error=str(error)[:200])
        try:
            log = read_log(run.run_id) if run.run_id else None
        except Exception:  # noqa: BLE001 — an unread log is no evidence either way
            log = None
        return run, log

    if not todo:
        return
    with ThreadPoolExecutor(max_workers=max(1, min(MAX_CONCURRENT, len(todo)))) as pool:
        answers = list(pool.map(launch, todo))
    for plan, (run, log) in zip(todo, answers):
        plan['run'] = run
        plan['run_id'] = run.run_id
        plan['status'] = run.status
        plan['items'] = sum(1 for i in run.items or [] if isinstance(i, dict))
        plan['billed_usd'] = _billed(run, budget.unit_cost)
        plan['ceiling_usd'] = max(MIN_CEILING_USD, plan['worst_usd']) if ceiling else None
        plan['log_read'] = log is not None
        found, unnamed = not_found_slugs(log)
        plan['not_found'], plan['not_found_unnamed'] = sorted(found), unnamed
        budget.charge('persona_profile', usd=plan['billed_usd'])


def _named(plan: dict) -> set[str]:
    """The run's pages its own log says were not found."""
    found = set(plan.get('not_found') or ())
    return {c for c in plan['companies'] if _tail(c) in found}


def _reruns(plans: list[dict], pages: dict, cfg: dict, outcome: dict) -> list[dict]:
    """A page any run's log named as not found stops `prepull:slug_not_found`
    for every pull; a run whose own log named one is done once more without
    every named page. Never a second re-run."""
    bad = set().union(*(_named(plan) for plan in plans)) if plans else set()
    out: list[dict] = []
    for plan in plans:
        for company in set(plan['companies']) & bad:
            outcome[(company, plan['key'])] = ('stop', 'prepull:slug_not_found',
                                               f"run {plan.get('run_id')}")
        if plan.get('run') is None or not _named(plan):
            continue          # no log named a page of its own: the run stands on its own
        plan['guard'] = 'prepull:slug_not_found'
        plan['superseded'] = True
        keep = [c for c in plan['companies'] if c not in bad]
        if len(keep) == 1:
            _single_page(keep[0], plan['key'], outcome)
        elif keep:
            out.append(_run_plan(plan['key'], keep, pages, cfg, rerun=True))
    return out


def _guard(plan: dict) -> str | None:
    """Why this run's items may not be cached, or None."""
    run = plan['run']
    if run.status != 'SUCCEEDED':
        return 'prepull:run_failed'
    known = {_tail(c) for c in plan['companies']}
    if plan.get('not_found_unnamed') or set(plan.get('not_found') or ()) - known:
        return 'prepull:slug_unknown'
    if set(plan.get('not_found') or ()):
        return 'prepull:slug_not_found'
    if not (run.events or {}).get('actor-start'):
        return 'prepull:no_start_fee'
    if plan['items'] >= plan['input']['maxItems']:
        return 'prepull:capped'
    if plan.get('ceiling_usd') is not None and plan['billed_usd'] >= plan['ceiling_usd'] - 1e-9:
        return 'prepull:ceiling'
    if plan.get('unattributed'):
        return 'prepull:unattributed'
    return None


def _decide(plans: list[dict], pages: dict, keys: list[str], cfg: dict, existing: dict,
            outcome: dict, fetched_at: str) -> dict[str, dict]:
    """Attribute every finished run's items, apply the guards, and return
    the cache entries; `outcome` gets every (page, pull) decision."""
    unit = cfg['unit_cost_usd']
    seen: set[str] = set()       # pages any batched pull attributed someone to
    for entry in existing.values():
        if entry.get('items'):
            seen.add(entry.get('company'))
    done = [p for p in plans if p['run'] is not None and p['run'].status == 'SUCCEEDED']
    # One run's people name a page's id for another run (module docstring, step 4).
    ids = pulls_mod.learn_ids([[i for i in p['run'].items or [] if isinstance(i, dict)] for p in done],
                              {c: page['names'] for c, page in pages.items()})
    for plan in done:
        run = plan['run']
        items = [i for i in run.items or [] if isinstance(i, dict)]
        names = {c: pages[c]['names'] for c in plan['companies'] if c in pages}
        plan['sets'] = pulls_mod.attribute(items, names, ids)
        plan['unattributed'] = sum(1 for s in plan['sets'] if not s)
        plan['attributed'] = {c: sum(1 for s in plan['sets'] if c in s) for c in plan['companies']}
        seen |= {c for s in plan['sets'] for c in s}

    entries: dict[str, dict] = {}
    for plan in plans:
        if plan.get('superseded') or plan.get('run') is None:
            continue
        key = plan['key']
        guard = _guard(plan)
        plan['guard'] = guard
        if guard is not None:
            detail = f"run {plan.get('run_id')}: {plan['status']} {plan['items']} items " \
                     f"${plan['billed_usd']:.4f}"
            for company in plan['companies']:
                outcome.setdefault((company, key), ('stop', guard, detail))
            continue
        run = plan['run']
        items = [i for i in run.items or [] if isinstance(i, dict)]
        starts = (run.events or {}).get('actor-start') or 1
        start_usd = min(plan['billed_usd'], starts * unit['persona_pull_run'])
        per_item = (plan['billed_usd'] - start_usd) / len(items) if items else 0.0
        cap = pulls_mod.company_cap(key, cfg)
        fhash = pulls_mod.filter_hash(key, cfg)
        plan['over_cap'] = 0
        for company in plan['companies']:
            if (company, key) in outcome:
                continue
            if company not in seen:
                outcome[(company, key)] = ('stop', 'prepull:no_items',
                                           'nobody attributed to this page in any batched pull')
                continue
            mine = [(i, s) for i, s in zip(items, plan['sets']) if company in s]
            share = start_usd / len(plan['companies']) + sum(per_item / len(s) for _, s in mine)
            over = max(0, len(mine) - cap)
            plan['over_cap'] += over
            entries[pulls_mod.cache_entry_id(company, key, fhash)] = {
                'company': company, 'linkedin': pages[company]['url'],
                'domains': pages[company]['domains'], 'key': key, 'filters': fhash,
                'run_id': plan.get('run_id'), 'fetched_at': fetched_at, 'usd': round(share, 6),
                'cap': cap, 'over_cap': over,
                'items': [{k: v for k, v in i.items() if k != '_meta'} for i, _ in mine]}
            flags = [('prepull:over_cap', f'{over} over the cap of {cap}')] if over else []
            if plan['rerun']:
                flags.append(('prepull:rerun', f"run {plan.get('run_id')}"))
            outcome[(company, key)] = ('pass', flags)
    return entries


def _settle_rows(stage, domains: list[str], keys: list[str], page_of: dict, outcome: dict) -> None:
    """Every batchable account's rows, in list order: a pass for each pull
    a cache entry was written for, else the guard that stopped it."""
    for domain in domains:
        company = page_of.get(domain)
        if company is None:
            continue
        for key in keys:
            row = f'pull:{domain}:{key}'
            decision = outcome.get((company, key), ('stop', 'prepull:run_failed', 'never run'))
            if decision[0] == 'pass':
                for code, detail in decision[1]:
                    stage.flag(row, code, detail=detail)
                stage.pass_on(row)
            else:
                stage.stop(row, decision[1], detail=decision[2])


# -------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python3 -m tools.finder prepull')
    parser.add_argument('--list', required=True, dest='list_path',
                        help="find.sh's list: '<batch label> <domain>' a line")
    parser.add_argument('--label', required=True,
                        help='names the outputs: runs/<date>-<label>-pulls.jsonl and the report')
    parser.add_argument('--cap-usd', type=float, default=None, dest='cap_usd',
                        help="spend cap; default the sum of every run's worst case")
    parser.add_argument('--runs-dir', default=None, dest='runs_dir', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    exit_code, _report = prepull(list_path=args.list_path, label=args.label, cap_usd=args.cap_usd,
                                 runs_directory=args.runs_dir)
    return exit_code


if __name__ == '__main__':
    sys.exit(main())
