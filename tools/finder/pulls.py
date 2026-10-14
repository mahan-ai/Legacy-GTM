"""
The LinkedIn people source of the find path: persona pulls per account on
`harvestapi~linkedin-company-employees`, one run per company per pull, all
launched at once (50 concurrent proven on 10-05). Which pulls run is
`persona_pulls.active` (`active_keys`); each key's filter is
`persona_pulls.pulls[key]` over `persona_pulls.common`:

    M  one search, 48 titles, no seniority filter  (active since 2026-10-14)

    the five it replaced, kept defined for the one-line rollback
    (`active` = ["E", "L", "A", "O", "X"]):
    E  seniority CXO + Owner/Partner           -> executives
    L  leasing manager-and-above titles        -> leasing heads and managers
    A  leasing agent titles, 5 a firm          -> leasing agents
    O  seniority VP + Director AND "Operations" -> heads of operations
    X  owner titles, CXO/Owner seniority out   -> owners the seniority tag misses

Why one search (Luka, 2026-10-14; `context/research/people-search-v2-2026-10-14.md`):
every run pays a $0.02 start fee, 80% of the five-pull bill, and LinkedIn
reads a title list as "any of these", so M returns who the five did for one
fee. The ledger unit is the pull row `pull:<domain>:<key>`: one per active
pull per account, each one pass or one stop. People are not judged here;
labelling decides who is a target, from the title, whatever pull found them.

Workers only call Apify. Every ledger write and every budget charge happens
in the main thread, in (account, pull) order, so a report is the same
whatever order the runs finished in.

**The pull cache** (`*-pulls.jsonl` in the runs dir). Before paying for a
single run, `run_pulls` looks for an entry with the same company page, pull
key and filters (`filter_hash`), fetched within `persona_pulls.cache_ttl_days`
(3). A hit becomes the very run a single pull would have returned (the
cached items, cut to the pull's own cap), flagged `linkedin:cached` and
charged nothing here: the report of the run that fetched it already carries
its bill, so a page two domains share, a retry, a relaunch or the other
batch system reading the same entry never counts it twice. A miss is a
single run, unchanged. Two writers, one format:
  - `prepull.py` (batched, OFF): `runs/<date>-<label>-pulls.jsonl`, its
    report holding the bill;
  - `find` itself (the repeat-search cache, 2026-10-14: 32% of Apify spend
    since 10-12 was relaunches searching the same page again): every live
    single run that SUCCEEDED with people and did not reach its charge
    ceiling goes into `cache_sink`, which `find_batch` writes (`write_cache`)
    as `runs/<date>-<find label>-pulls.jsonl` just before its report, so
    both batch systems commit it with the batch's run files. The `.jsonl`
    suffix keeps it out of every `*-find-<slug>*.json` report glob.
`cache_ttl_days` 0 (or less) turns the cache off: nothing read, nothing
written, every pull searched live (the exact pre-2026-10-14 behaviour).
An empty answer is never cached (a re-run costs $0.02 and a blank may be
LinkedIn's, not the firm's). A repair searches another page, so it misses.
Only a live Apify client reads or writes: a replay or a stand-in never
reads live data and never writes fixture data where a live run would read it.
A file that is not readable JSON, or an entry not shaped like one, or one
filed under an id its own company, key and filters do not make, is skipped.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

from .apify import MIN_CEILING_USD, charge_ceiling
from .budget import Budget
from .models import Account, ApifyRun, SourceRecord, linkedin_profile_url, split_name

# The five pulls of 2026-10-12, the rollback value of `persona_pulls.active`.
LEGACY_KEYS = ('E', 'L', 'A', 'O', 'X')

_COMPANY_SLUG = re.compile(r'/company/([^/?#]+)', re.IGNORECASE)
_NAME_NOISE = frozenset({'llc', 'inc', 'corp', 'co', 'ltd', 'lp', 'llp', 'the', 'company'})
# Words too common among PM firms to tell two pages of one batched run apart
# (attribution's last step); a firm's own name word (cullinan, lovett) does.
_GENERIC_WORDS = frozenset({
    'property', 'properties', 'management', 'mgmt', 'group', 'home', 'homes', 'real', 'estate',
    'realty', 'realtors', 'service', 'services', 'residential', 'rental', 'rentals', 'apartment',
    'apartments', 'living', 'community', 'communities', 'partner', 'partners', 'associates',
    'capital', 'investment', 'investments', 'development', 'holdings', 'enterprises', 'leasing',
    'housing', 'solutions', 'international', 'national', 'american', 'and', 'pllc'})
BATCH_MODE = 'all_at_once'
# `.jsonl` (one JSON object on one line): no batch system's `*-find-<slug>*.json`
# report glob can ever take a cache file for a report (2026-10-14 review).
CACHE_SUFFIX = '-pulls.jsonl'
# read only: what both writers named it before 2026-10-14 (3-day TTL)
LEGACY_CACHE_SUFFIX = '-pulls.json'


def active_keys(config: dict) -> tuple[str, ...]:
    """The pulls `find` runs, in order: `persona_pulls.active`. Raises
    ValueError when it is missing, empty, repeats a key or names a pull
    `persona_pulls.pulls` does not define, so a bad config stops a run
    before any spend instead of silently searching nothing."""
    pulls = config['persona_pulls']
    keys = tuple(pulls.get('active') or ())
    unknown = [k for k in keys if k not in pulls['pulls'] or k not in pulls['expected_profiles']]
    if not keys or unknown or len(set(keys)) != len(keys):
        raise ValueError(f"persona_pulls.active {list(keys)!r}: name each pull once, every one "
                         f"defined in persona_pulls.pulls and expected_profiles "
                         f"(unknown: {unknown}); rollback is {list(LEGACY_KEYS)}")
    return keys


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
    matches = [key for key in pulls
               if all(k in input and input[k] == v for k, v in pulls[key].items())]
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


# ------------------------------------------------- the batched-pull cache


def company_key(url: str | None) -> str | None:
    """A company page as a cache key: `linkedin.com/company/<slug>`,
    case-folded, without scheme, www., query or trailing slash; None when
    the URL names no company page."""
    match = _COMPANY_SLUG.search(url or '')
    slug = unquote(match.group(1)).strip().casefold() if match else ''
    return f'linkedin.com/company/{slug}' if slug else None


def is_numeric_company(url: str | None) -> bool:
    """`linkedin.com/company/83172963`: never batched. In the probe such a
    page returned nobody batched against 6 people singly."""
    key = company_key(url)
    return bool(key) and key.rsplit('/', 1)[-1].isdigit()


def company_cap(key: str, config: dict) -> int:
    """The most profiles a single run of this pull returns for one company."""
    pulls = config['persona_pulls']
    merged = {**pulls['common'], **pulls['pulls'][key]}
    return min(v for v in (merged.get('maxItems'), merged.get('maxItemsPerCompany')) if v)


def filter_hash(key: str, config: dict) -> str:
    """The pull's actor and single-run input without its company, hashed: a
    cache entry made by another actor, or under other filters or caps, is
    never a hit."""
    pulls = config['persona_pulls']
    body = json.dumps({'key': key, 'actor': pulls['actor'], **pulls['common'], **pulls['pulls'][key]},
                      sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(body.encode()).hexdigest()[:16]


def cache_entry_id(company: str, key: str, fhash: str) -> str:
    return f'{company}|{key}|{fhash}'


def batched_input(companies: list[str], key: str, config: dict) -> dict:
    """One run for up to `batch.chunk` company pages. Only `all_at_once`
    shares one start fee (`one_by_one` charges one per company, vendor
    readme), and there `maxItems` is a total for the run with no
    per-company cap, so both caps carry the sum of the per-company caps:
    the shape probe run KzLvTtTmiAMs1mcum ran (5 companies, one fee)."""
    pulls = config['persona_pulls']
    total = company_cap(key, config) * len(companies)
    return {'companies': list(companies), **pulls['common'], **pulls['pulls'][key],
            'companyBatchMode': BATCH_MODE, 'maxItems': total, 'maxItemsPerCompany': total}


def _name_words(name: str | None) -> set[str]:
    return {w for w in _company_tokens(name).split()
            if len(w) >= 3 and not w.isdigit() and w not in _GENERIC_WORDS}


def _position_ids(position: dict) -> set[str]:
    ids = {str(position['companyId']).strip()} if position.get('companyId') else set()
    for field in ('companyLinkedinUrl', 'companyUrl'):
        slug = _slug(position.get(field))
        if slug and slug.isdigit():
            ids.add(slug)
    return ids


def _positions(item: dict) -> list[dict]:
    positions = [p for p in (item.get('currentPositions') or []) if isinstance(p, dict)]
    if not positions and item.get('company'):
        positions = [{'companyName': item.get('company')}]
    return positions


def _index(pages: dict[str, list[str]]) -> tuple[dict, dict, dict]:
    """(slug -> page, normalised name -> pages, distinctive word -> pages)."""
    by_slug: dict[str, str] = {}
    by_name: dict[str, set[str]] = {}
    by_word: dict[str, set[str]] = {}
    for company, names in pages.items():
        slug = company.rsplit('/', 1)[-1]
        by_slug[slug] = company
        for name in [*names, slug.replace('-', ' ')]:
            norm = _company_tokens(name)
            if norm:
                by_name.setdefault(norm, set()).add(company)
            for word in _name_words(name):
                by_word.setdefault(word, set()).add(company)
    return by_slug, by_name, by_word


def _named(position: dict, by_slug: dict, by_name: dict) -> tuple[str | None, bool]:
    """(the one page this position's company slug or name points at, whether
    by slug); (None, False) when none or two."""
    slug = _slug(position.get('companyLinkedinUrl')) or _slug(position.get('companyUrl'))
    universal = (position.get('companyUniversalName') or '').strip().casefold()
    for candidate in (slug, universal):
        if candidate and candidate in by_slug:
            return by_slug[candidate], True
    owners = by_name.get(_company_tokens(position.get('companyName')), set())
    return (next(iter(owners)), False) if len(owners) == 1 else (None, False)


def learn_ids(item_lists: list[list[dict]], pages: dict[str, list[str]]) -> dict[str, str]:
    """{LinkedIn company id: page}, learned from every item given (a whole
    round's runs, so one run's evidence serves another): a page's id is the
    id most of the people named for it carry, strictly ahead of any other,
    one vote per person. An id that is two pages' id is nobody's. A batched
    run searches each page by its id, so each page has one; the rest are
    people's other jobs."""
    by_slug, by_name, _ = _index(pages)
    votes: dict[str, dict[str, int]] = {}
    for items in item_lists:
        for item in items:
            mine: set[tuple[str, str]] = set()
            for position in _positions(item):
                page, _ = _named(position, by_slug, by_name)
                if page is not None:
                    mine |= {(page, cid) for cid in _position_ids(position)}
            for page, cid in mine:
                counts = votes.setdefault(page, {})
                counts[cid] = counts.get(cid, 0) + 1
    claimed: dict[str, set[str]] = {}
    for page, counts in votes.items():
        top = max(counts.values())
        best = [cid for cid, n in counts.items() if n == top]
        if len(best) == 1:
            claimed.setdefault(best[0], set()).add(page)
    return {cid: next(iter(owners)) for cid, owners in claimed.items() if len(owners) == 1}


def attribute(items: list[dict], pages: dict[str, list[str]],
              ids: dict[str, str] | None = None) -> list[set[str]]:
    """Which of a batched run's company pages each item belongs to. Apify
    does not say: every item's `_meta.query.currentCompanies` lists every
    page of the run. `pages` is {company_key: [the account names on it]};
    `ids` is `learn_ids` over the whole round (default: over these items).
    From the person's current positions, in three steps, the first that
    answers wins:
      1. the position's company slug, or its normalised company name equal
         to one page's name (an account name or the page slug's words);
         a name whose position carries another page's id, or not its own
         page's id, answers nothing (a namesake firm);
      2. the page's LinkedIn company id (GOAL Property Services, LLC is
         Bridge Homes' id 16201437);
      3. a distinctive name word (not generic, three letters or more) that
         only one page of the run carries (THE LOVETT COMPANY -> lovett),
         only when every position's words point at that same page and no
         position carries another page's id (a side job at a foundation
         named like another page is no claim).
    A name, id or word that points at two pages answers nothing. Steps 1
    and 2 may tie one person to two pages (two positions); step 3 only to
    one. An empty set is an item nobody can claim: its run is never cached.
    All 20 probe items attribute this way."""
    by_slug, by_name, by_word = _index(pages)
    if ids is None:
        ids = learn_ids([items], pages)
    own = {page: cid for cid, page in ids.items()}

    def foreign(position: dict, page: str | None) -> bool:
        # the position carries an id that is some other page's
        return any(ids.get(cid) not in (None, page) for cid in _position_ids(position))

    out: list[set[str]] = [set() for _ in items]
    for i, item in enumerate(items):
        for position in _positions(item):
            page, by_slug_hit = _named(position, by_slug, by_name)
            if page is None:
                continue
            carried = _position_ids(position)
            namesake = not by_slug_hit and (
                foreign(position, page) or (carried and page in own and own[page] not in carried))
            if not namesake:
                out[i].add(page)
    for i, item in enumerate(items):
        if out[i]:
            continue
        for position in _positions(item):
            for cid in _position_ids(position):
                if ids.get(cid) in pages:
                    out[i].add(ids[cid])
    for i, item in enumerate(items):
        if out[i]:
            continue
        positions = _positions(item)
        pointed = [{c for w in _name_words(p.get('companyName')) if len(by_word.get(w, ())) == 1
                    for c in by_word[w]} for p in positions]
        if not pointed or any(p != pointed[0] for p in pointed) or len(pointed[0]) != 1:
            continue
        page = next(iter(pointed[0]))
        if not any(foreign(p, page) for p in positions):
            out[i] = {page}
    return out


def _parse_ts(value) -> datetime | None:
    try:
        return datetime.strptime(str(value), '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def load_cache(directory: str, *, ttl_days: float,
               now: datetime | None = None) -> dict[str, dict]:
    """{entry id: entry} from every `*-pulls.jsonl` (and the legacy
    `*-pulls.json`) in `directory`, only entries fetched within `ttl_days`
    (the newest wins). Read only. A file that is not readable JSON, an entry
    not shaped like one, or an entry filed under an id that its own company,
    key and filters do not make (a hand edit or a foreign file: it would
    answer another page) is skipped: the pull then runs singly, as it would
    with no cache."""
    now = now or datetime.now(timezone.utc)
    floor = (now - timedelta(days=ttl_days + 1)).date().isoformat()
    out: dict[str, dict] = {}
    paths = sorted(glob.glob(os.path.join(directory, f'*{CACHE_SUFFIX}'))
                   + glob.glob(os.path.join(directory, f'*{LEGACY_CACHE_SUFFIX}')))
    for path in paths:
        if os.path.basename(path)[:10] < floor:
            continue
        try:
            with open(path) as f:
                doc = json.load(f)
            entries = doc.get('entries') if isinstance(doc, dict) else None
        except (OSError, ValueError):
            continue
        if not isinstance(entries, dict):
            continue
        for entry_id, entry in entries.items():
            if not isinstance(entry, dict) or not isinstance(entry.get('items'), list) \
                    or not isinstance(entry.get('usd'), (int, float)):
                continue
            if entry_id != cache_entry_id(str(entry.get('company') or ''),
                                          str(entry.get('key') or ''),
                                          str(entry.get('filters') or '')):
                continue
            fetched = _parse_ts(entry.get('fetched_at'))
            fresh = fetched is not None and (
                now - timedelta(days=ttl_days) <= fetched <= now + timedelta(minutes=5))
            if not fresh:
                continue
            newer = entry_id not in out or str(entry['fetched_at']) > str(out[entry_id]['fetched_at'])
            if newer:
                out[entry_id] = entry
    return out


def _live(apify) -> bool:
    """The cache holds what live Apify returned: only a live client
    (`ApifyClient`, `takes_max_charge`) may read or write it. Fixture
    replays and stand-ins never do. Batching (`persona_pulls.batch`) has
    nothing to do with it: the repeat-search cache works with it off."""
    return bool(getattr(apify, 'takes_max_charge', False))


def cache_ttl_days(config: dict) -> float:
    """`persona_pulls.cache_ttl_days` (3); 0 or less turns the cache off."""
    pulls = config['persona_pulls']
    return float(pulls.get('cache_ttl_days', (pulls.get('batch') or {}).get('ttl_days', 3)))


def cache_entry(account: Account, key: str, run: ApifyRun, config: dict, *, label: str,
                fetched_at: str) -> dict:
    """One single run's answer as a cache entry, prepull's format: the page,
    the pull and its filters, the run, when, what it billed (for reading:
    a hit charges nothing) and its items without `_meta` (the actor's echo
    of the query, half an item's size)."""
    return {'company': company_key(account.linkedin), 'linkedin': account.linkedin,
            'domains': [account.domain], 'key': key, 'filters': filter_hash(key, config),
            'run_id': run.run_id, 'fetched_at': fetched_at, 'usd': round(float(run.usd or 0.0), 6),
            'cap': company_cap(key, config), 'over_cap': 0, 'label': label,
            'items': [{k: v for k, v in i.items() if k != '_meta'}
                      for i in (run.items or []) if isinstance(i, dict)]}


def cache_path(directory: str, run_id: str) -> str:
    """`<directory>/<run_id>-pulls.jsonl`, or `-2`, `-3`... when taken (a
    prepull of the same label), never over another file."""
    path, n = os.path.join(directory, f'{run_id}{CACHE_SUFFIX}'), 2
    while os.path.exists(path):
        path = os.path.join(directory, f'{run_id}-{n}{CACHE_SUFFIX}')
        n += 1
    return path


def write_cache(path: str, entries: dict[str, dict], *, label: str, ttl_days: float,
                written: str) -> str:
    """Writes the cache file aside, then renames it into place: a finder
    globbing `*-pulls.jsonl` at this moment never reads half a file (the
    aside name does not end in -pulls.jsonl). A failed write removes the
    aside file before it raises: it carries the batch label, so a batch
    system's run-file glob would otherwise commit it. Returns `path`."""
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    aside = f'{path}.tmp'
    try:
        with open(aside, 'w') as f:
            json.dump({'kind': 'finder-pulls-cache', 'label': label, 'written': written,
                       'ttl_days': ttl_days, 'entries': entries}, f, separators=(',', ':'))
            f.write('\n')
        os.replace(aside, path)
    except BaseException:
        try:
            os.remove(aside)
        except OSError:
            pass
        raise
    return path


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def run_pulls(accounts: list[Account], stage, *, apify, config: dict, budget: Budget,
              suffix: str = '', cache_dir: str | None = None,
              cache_sink: dict | None = None, label: str = ''
              ) -> tuple[list[SourceRecord], dict[str, dict[str, str]]]:
    """Run the active persona pulls (`active_keys`) for every account.
    Returns the records in (account, pull, item) order and {domain: {pull:
    'passed' | stop code}}, which the result stage reads to decide whether
    an account was fully searched. `suffix` ':r' ledgers a repair's second
    set of pulls on the same stage (`find._repair_step`). A pull the cache
    in `cache_dir` answers (module docstring; `find` passes its runs dir,
    None reads no cache) is not run; its records are built exactly as the
    single run's would be.
    `cache_sink`, when given, receives {entry id: entry} for every live run
    worth caching (module docstring); `label` names the run in each entry."""
    pulls_cfg = config['persona_pulls']
    unit = config['unit_cost_usd']
    actor = pulls_cfg['actor']
    rows = [(account, key) for account in accounts for key in active_keys(config)]
    stage.arrive([pull_row_id(a, k, suffix) for a, k in rows])
    status: dict[str, dict[str, str]] = {a.domain: {} for a in accounts}
    cache: dict[str, dict] = {}
    caching = _live(apify) and cache_ttl_days(config) > 0
    if cache_dir and caching:
        cache = load_cache(cache_dir, ttl_days=cache_ttl_days(config))

    def stop(account: Account, key: str, reason: str, detail: str = '') -> None:
        stage.stop(pull_row_id(account, key, suffix), reason, detail=detail)
        status[account.domain][key] = reason

    scheduled: list[tuple[Account, str, dict, dict | None]] = []
    reserved = 0.0
    for account, key in rows:
        if not account.linkedin:
            stop(account, key, 'linkedin:no_company_linkedin')
            continue
        hit = cache.get(cache_entry_id(company_key(account.linkedin) or '', key,
                                       filter_hash(key, config))) if cache else None
        if hit is not None:
            scheduled.append((account, key, pull_input(account, key, config), hit))
            continue
        if apify is None:
            stop(account, key, 'linkedin:actor_failed', 'APIFY_TOKEN not set')
            continue
        est = pulls_cfg['expected_profiles'][key] * unit['persona_profile'] + unit['persona_pull_run']
        if budget.spent_usd + reserved + est > budget.cap_usd:
            stop(account, key, 'linkedin:budget_exceeded', f'est ${est:.3f}')
            continue
        reserved += est
        scheduled.append((account, key, pull_input(account, key, config), None))

    # Each run's hard ceiling is what is left of the budget; nothing is
    # charged until every run has finished, so all of them see the same.
    ceiling = charge_ceiling(apify, budget)
    # what Apify enforces: never under its minimum (`apify.run_actor`)
    ceiling_usd = (max(MIN_CEILING_USD, ceiling['max_charge_usd'])
                   if 'max_charge_usd' in ceiling else None)

    def launch(payload: dict) -> ApifyRun:
        return apify.run_actor(actor, payload, timeout_s=pulls_cfg['timeout_s'], **ceiling)

    def cached_run(key: str, hit: dict) -> ApifyRun:
        # the single run's own cap: a batched run has none per company
        return ApifyRun(actor=actor, status='SUCCEEDED', usd=float(hit['usd']),
                        items=[i for i in hit['items'] if isinstance(i, dict)][:company_cap(key, config)],
                        run_id=hit.get('run_id'))

    live = [payload for _, _, payload, hit in scheduled if hit is None]
    answers: list[ApifyRun] = []
    if live:
        workers = max(1, min(pulls_cfg['max_concurrent'], len(live)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(launch, payload) for payload in live]
            for future in futures:
                try:
                    answers.append(future.result())
                except Exception as error:  # a transport failure is a failed run, not a crash
                    answers.append(ApifyRun(actor=actor, status='ERROR', items=[], usd=0.0,
                                            error=str(error)[:200]))
    answered = iter(answers)
    results = [cached_run(key, hit) if hit is not None else next(answered)
               for _, key, _, hit in scheduled]
    fetched_at = _now_iso()

    records: list[SourceRecord] = []
    by_id: dict[str, dict[str, SourceRecord]] = {a.domain: {} for a in accounts}
    seq: dict[str, int] = {a.domain: 0 for a in accounts}
    for (account, key, payload, hit), run in zip(scheduled, results):
        items = [i for i in (run.items or []) if isinstance(i, dict)]
        row = pull_row_id(account, key, suffix)
        at_ceiling = False
        if hit is not None:
            # paid for and reported once, by the run that fetched it
            billed = (f"${run.usd:.4f} billed on {hit['label']}, $0 here" if hit.get('label')
                      else f"share ${run.usd:.4f} on the prepull report")
            stage.flag(row, 'linkedin:cached',
                       detail=f"run {hit.get('run_id')} fetched {hit.get('fetched_at')}, {billed}")
        else:
            # What Apify billed (`apify.run_actor` waits for the charges to
            # land); only when it reported nothing, the floor at the actor's
            # prices: the start fee plus each profile (2026-10-14 audit).
            floor = len(items) * unit['persona_profile'] + unit['persona_pull_run']
            budget.charge('persona_profile', usd=run.billed_or(floor))
            # A run that hit its ceiling ended SUCCEEDED with fewer items,
            # silently. Apify stops before the profile that would go over it,
            # so the bill lands up to one profile under the ceiling: at it
            # means one more profile would not have fit.
            at_ceiling = ceiling_usd is not None and (
                float(run.usd or 0.0) + unit['persona_profile'] > ceiling_usd + 1e-9)
        if run.status != 'SUCCEEDED':
            stop(account, key, 'linkedin:actor_failed', f'{run.status}: {(run.error or "")[:200]}')
            continue
        if not items:
            stop(account, key, 'linkedin:empty')
            continue
        cap = company_cap(key, config)
        if len(items) >= cap:
            stage.flag(row, 'linkedin:capped', detail=f'{len(items)} items')
        elif at_ceiling:
            stage.flag(row, 'linkedin:capped',
                       detail=f'{len(items)} items: the run reached its ${ceiling_usd:.2f} '
                              f'charge ceiling')
        if hit is None and cache_sink is not None and caching and run.run_id \
                and not at_ceiling and company_key(account.linkedin):
            entry = cache_entry(account, key, run, config, label=label, fetched_at=fetched_at)
            cache_sink[cache_entry_id(entry['company'], key, entry['filters'])] = entry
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
