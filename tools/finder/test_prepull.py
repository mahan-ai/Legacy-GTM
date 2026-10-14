"""
Tests for the batched people search (Luka, 2026-10-14): `prepull.py`, the
batched-input, attribution and cache helpers in `pulls.py`, and the cache
lookup in `pulls.run_pulls`. Built on probe run KzLvTtTmiAMs1mcum's own
items (`fixtures/prepull/probe_batched_x.json`). Stdlib only, no network:

    python3 -m tools.finder.test_prepull
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
from datetime import datetime, timedelta, timezone


def _no_network(*args, **kwargs):
    raise AssertionError('network call in test')


urllib.request.urlopen = _no_network  # every test below must stay off the network

from ..ingest.ledger import Ledger  # noqa: E402
from . import __main__ as cli  # noqa: E402
from . import prepull as prepull_mod  # noqa: E402
from . import pulls  # noqa: E402
from .budget import Budget  # noqa: E402
from .config import load as load_config  # noqa: E402
from .find_fixtures import FixtureFindAttio  # noqa: E402
from .models import Account, ApifyRun  # noqa: E402
from .reasons import FIND_FLAGS, FIND_REASONS  # noqa: E402

FAILURES: list[str] = []
_HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = load_config()
# Batching is a five-pull feature (its keys are E, L, O, X; A never batches)
# and stays OFF. Its tests run on the rollback (`active` = the five pulls):
# with `active` ["M"] no batch key is active and prepull exits 2
# (`test_keys_follow_active`).
CONFIG['persona_pulls']['active'] = list(pulls.LEGACY_KEYS)
UNIT = CONFIG['unit_cost_usd']
# The finder reads the cache against the real clock, so the tests write
# entries fetched now.
NOW = datetime.now(timezone.utc).replace(microsecond=0)
DAY = NOW.date().isoformat()
with open(os.path.join(_HERE, 'fixtures', 'prepull', 'probe_batched_x.json')) as _f:
    PROBE = json.load(_f)


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def enabled(**batch) -> dict:
    cfg = copy.deepcopy(CONFIG)
    cfg['persona_pulls']['batch'] = {**cfg['persona_pulls']['batch'], 'enabled': True, **batch}
    return cfg


def account(domain: str, name: str, linkedin: str | None) -> Account:
    return Account(record_id=f'rec-{domain}', name=name, domain=domain, linkedin=linkedin,
                   employee_range=None, sub_niche=[], sweep_state=None, catch_all=None,
                   email_convention=None)


def attio_record(domain: str, name: str, linkedin: str | None) -> dict:
    return {'id': {'record_id': f'rec-{domain}'},
            'values': {'name': [{'value': name}], 'domains': [{'domain': domain}],
                       'linkedin': [{'value': linkedin}] if linkedin else []}}


def person(first: str, last: str, company: str, title: str = 'Owner', cid: str | None = None) -> dict:
    return {'linkedinUrl': f'https://www.linkedin.com/in/ACwAA{first}{last}',
            'firstName': first, 'lastName': last,
            'currentPositions': [{'companyName': company, 'title': title, 'companyId': cid}]}


def key_of(payload: dict) -> str | None:
    """Which pull a (batched) input is: the most specific filter whose keys,
    caps aside, are all present with equal values."""
    specs = CONFIG['persona_pulls']['pulls']
    hits = [k for k, spec in specs.items()
            if all(payload.get(f) == v for f, v in spec.items()
                   if f not in ('maxItems', 'maxItemsPerCompany'))]
    return max(hits, key=lambda k: len(specs[k])) if hits else None


class FakeApify:
    """A live-looking client (`takes_max_charge`): each run answered by
    `answer(input, n)` -> {status, items, usd, events, run_id, error}; usd
    defaults to the true price of what it returned."""
    takes_max_charge = True

    def __init__(self, answer) -> None:
        self.answer = answer
        self.calls: list[dict] = []
        self._lock = threading.Lock()

    def run_actor(self, actor: str, input: dict, *, timeout_s=None, max_charge_usd=None) -> ApifyRun:
        with self._lock:
            n = len(self.calls) + 1
            self.calls.append({'actor': actor, 'input': json.loads(json.dumps(input)),
                               'max_charge_usd': max_charge_usd, 'n': n})
        a = self.answer(input, n) or {}
        items = list(a.get('items') or [])
        events = a.get('events', {'actor-start': 1, 'short-profile': len(items)})
        usd = a.get('usd', round(events.get('actor-start', 0) * 0.02 + len(items) * 0.0025, 6))
        return ApifyRun(actor=actor, status=a.get('status', 'SUCCEEDED'), items=items,
                        usd=usd, run_id=a.get('run_id', f'run{n}'), events=events,
                        error=a.get('error'))


class Boom:
    """Any use is a failure: the disabled path must touch nothing."""
    takes_max_charge = True

    def __getattr__(self, name):
        raise AssertionError(f'touched {name}')


ACCOUNTS = [('alpha.com', 'Alpha Property Management', 'https://www.linkedin.com/company/alpha-pm'),
            ('beta.com', 'Beta Homes', 'https://www.linkedin.com/company/beta-homes'),
            ('gamma.com', 'Gamma Realty', 'https://www.linkedin.com/company/gamma-realty'),
            ('numeric.com', 'Numeric Rentals', 'https://www.linkedin.com/company/12345'),
            ('nolink.com', 'No Link Rentals', None)]


def write_list(tmp: str, domains: list[str]) -> str:
    path = os.path.join(tmp, '2026-10-14-t-find.txt')
    with open(path, 'w') as f:
        f.write(''.join(f't-b1 {d}\n' for d in domains))
    return path


def by_company(people: dict):
    """An answer: per company page in the input, `people[(slug, key)]` people."""
    names = {url.rsplit('/', 1)[-1]: name for _, name, url in ACCOUNTS if url}

    def answer(payload: dict, n: int) -> dict:
        key = key_of(payload)
        items = []
        for url in payload['companies']:
            slug = url.rsplit('/', 1)[-1]
            for i in range(people.get((slug, key), 0)):
                items.append(person(f'P{key}{i}', slug.replace('-', ''), names[slug]))
        return {'items': items}
    return answer


def run_prepull(tmp: str, cfg: dict, apify, *, domains=None, logs=None, cap_usd=None,
                label='t-prepull', records=None):
    """prepull() against `cfg`, fake Attio/Apify/logs, writing into `tmp`."""
    domains = domains or [d for d, _, _ in ACCOUNTS] + ['missing.com']
    attio = FixtureFindAttio(records if records is not None
                             else [attio_record(*a) for a in ACCOUNTS])
    saved = prepull_mod.load_config
    prepull_mod.load_config = lambda: copy.deepcopy(cfg)
    try:
        return prepull_mod.prepull(
            list_path=write_list(tmp, domains), label=label, cap_usd=cap_usd, runs_directory=tmp,
            now=NOW, clients={'attio': attio, 'apify': apify,
                              'read_log': lambda run_id: (logs or {}).get(run_id, '')})
    finally:
        prepull_mod.load_config = saved


def rows(report: dict) -> dict[str, str]:
    """{row id: stop reason} of the prepull stage (passed rows are absent)."""
    stage = next(s for s in report['stages'] if s['name'] == 'prepull')
    out = {s['id']: s['reason'] for s in stage['stopped']}
    return out


def flags(report: dict) -> list[tuple[str, str]]:
    stage = next(s for s in report['stages'] if s['name'] == 'prepull')
    return [(f['id'], f['reason']) for f in stage['flags']]


def cache_of(report: dict) -> dict:
    with open(report['report']['cache']) as f:
        return json.load(f)


def find_stage() -> tuple[Ledger, object]:
    led = Ledger('finder-find', FIND_REASONS, FIND_FLAGS)
    return led, led.stage('linkedin')


def stage_dict(led: Ledger, name: str = 'linkedin') -> dict:
    return next(s for s in led.to_dict() if s['name'] == name)


def record_view(records) -> list[tuple]:
    return [(r.first_name, r.last_name, r.job_title, r.linkedin, r.urn, r.profile_company,
             r.company_match, r.current, tuple(r.pulls)) for r in records]


def write_cache(directory: str, entries: dict, name: str = 'x-prepull-pulls.json') -> str:
    path = os.path.join(directory, f'{DAY}-{name}')
    with open(path, 'w') as f:
        json.dump({'kind': 'finder-pulls-cache', 'entries': entries}, f)
    return path


def entry(company_url: str, key: str, items: list, usd: float, cfg: dict = CONFIG,
          fetched: datetime = NOW, run_id: str = 'batch1') -> tuple[str, dict]:
    company = pulls.company_key(company_url)
    fhash = pulls.filter_hash(key, cfg)
    return pulls.cache_entry_id(company, key, fhash), {
        'company': company, 'key': key, 'filters': fhash, 'run_id': run_id,
        'fetched_at': fetched.strftime('%Y-%m-%dT%H:%M:%SZ'), 'usd': usd, 'items': items}


# ------------------------------------------------------------ the helpers


def test_batched_input_shape() -> None:
    urls = [f'https://www.linkedin.com/company/firm-{i}' for i in range(10)]
    e = pulls.batched_input(urls, 'E', CONFIG)
    check('E: all_at_once, both caps the total of 10 x 15',
          (e['companyBatchMode'], e['maxItems'], e['maxItemsPerCompany']), ('all_at_once', 150, 150))
    check('E: the filter and the Short mode ride along',
          (e['seniorityLevelIds'], e['profileScraperMode'], e['companies']),
          (['310', '320'], 'Short ($4 per 1k)', urls))
    check('L total 10 a page, O 15, X 50',
          [pulls.batched_input(urls[:3], k, CONFIG)['maxItems'] for k in ('L', 'O', 'X')],
          [30, 45, 150])
    probe = PROBE['input']
    ours = pulls.batched_input(probe['companies'], 'X', CONFIG)
    check("the probe's live input, caps aside, is what batched_input builds",
          {k: v for k, v in ours.items() if not k.startswith('maxItems')},
          {k: v for k, v in probe.items() if not k.startswith('maxItems')})
    check('company_key folds case, scheme, www and slash',
          pulls.company_key('HTTP://WWW.LinkedIn.com/company/The-Lovett-Group/?x=1'),
          'linkedin.com/company/the-lovett-group')
    check('numeric pages are known', (pulls.is_numeric_company(probe['companies'][2]),
                                      pulls.is_numeric_company(probe['companies'][0])), (True, False))
    check('the cap a single run returns per company',
          [pulls.company_cap(k, CONFIG) for k in pulls.LEGACY_KEYS], [15, 10, 5, 15, 50])
    changed = copy.deepcopy(CONFIG)
    changed['persona_pulls']['pulls']['X']['jobTitles'].append('Proprietor')
    check('a filter change changes the hash',
          (pulls.filter_hash('X', CONFIG) == pulls.filter_hash('X', changed),
           pulls.filter_hash('E', CONFIG) == pulls.filter_hash('E', changed)), (False, True))
    other = copy.deepcopy(CONFIG)
    other['persona_pulls']['actor'] = 'someone~linkedin-company-employees'
    check('another actor with the same input shape changes every hash',
          any(pulls.filter_hash(k, CONFIG) == pulls.filter_hash(k, other) for k in pulls.LEGACY_KEYS),
          False)


def probe_pages() -> dict[str, list[str]]:
    return {pulls.company_key(a['linkedin']): [a['name']] for a in PROBE['accounts']}


def test_attribution_of_the_probe() -> None:
    items = PROBE['items']
    sets = pulls.attribute(items, probe_pages())
    check('all 20 probe items attributed, each to one page',
          (len(items), sum(1 for s in sets if len(s) == 1)), (20, 20))
    counts = {}
    for s in sets:
        for c in s:
            counts[c.rsplit('/', 1)[-1]] = counts.get(c.rsplit('/', 1)[-1], 0) + 1
    check('11 Cullinan, 6 Bridge Homes, 3 Lovett, none at the numeric page or Palladium',
          counts, {'cullinan-properties': 11, 'bridgehomes': 6, 'the-lovett-group': 3})
    who = {f"{i['firstName']} {i['lastName']}".strip(): next(iter(s)).rsplit('/', 1)[-1]
           for i, s in zip(items, sets)}
    check('step 2: GOAL Property Services carries Bridge Homes\' id 16201437',
          who['Rick Noble'], 'bridgehomes')
    check('step 2: John B. Lovett & Associates carries the Lovett id', who['Eugene V. Gardner'],
          'the-lovett-group')
    check('step 3: THE LOVETT COMPANY, LLC by its word lovett', who['Ellen Kornfeld'],
          'the-lovett-group')
    check('step 1: Cullinan Properties, LTD. by name', who["Gary O'Nesti"], 'cullinan-properties')
    check('every item lists all 5 pages in _meta; attribution never reads it',
          {len(i['_meta']['query']['currentCompanies']) for i in items}, {5})


def test_attribution_refuses_guesses() -> None:
    pages = {'linkedin.com/company/summit-pm': ['Summit Property Management'],
             'linkedin.com/company/summit-realty': ['Summit Realty Group'],
             'linkedin.com/company/oak-a': ['Oak Properties'],
             'linkedin.com/company/oak-b': ['Oak Properties'],
             'linkedin.com/company/harbor': ['Harbor Rentals']}
    items = [person('A', 'One', 'Summit Residential'),          # word summit on two pages
             person('B', 'Two', 'Oak Properties LLC'),          # the same name on two pages
             person('C', 'Three', 'Unrelated Holdings'),        # nobody's word
             person('D', 'Four', 'Harbor Rentals, Inc.'),       # step 1
             person('E', 'Five', 'Harbor Leasing Co', cid='9'), # step 3: harbor
             {'firstName': 'F', 'lastName': 'Six'}]             # no position at all
    sets = pulls.attribute(items, pages)
    check('ambiguous words, twin names, strangers and no position: nobody claims them',
          [sorted(s) for s in sets],
          [[], [], [], ['linkedin.com/company/harbor'], ['linkedin.com/company/harbor'], []])
    two = pulls.attribute([{'firstName': 'G', 'lastName': 'Seven', 'currentPositions': [
        {'companyName': 'Harbor Rentals'}, {'companyName': 'Summit Property Management'}]}], pages)
    check('two current positions at two pages of the run: both claim the person',
          sorted(two[0]), ['linkedin.com/company/harbor', 'linkedin.com/company/summit-pm'])
    # a second job must never move a person to another page (2026-10-14 review)
    two_pages = {'linkedin.com/company/cullinan-properties': ['Cullinan Properties'],
                 'linkedin.com/company/the-lovett-group': ['The Lovett Group']}
    staff = [person('C1', 'Cull', 'Cullinan Properties', cid='531094'),
             person('C2', 'Cull', 'Cullinan Properties', cid='531094'),
             person('L1', 'Lov', 'The Lovett Group', cid='1711986'),
             person('L2', 'Lov', 'The Lovett Group', cid='1711986')]
    holding = {'firstName': 'H', 'lastName': 'Hold', 'currentPositions': [
        {'companyName': 'CP Holdings LLC', 'companyId': '531094'},
        {'companyName': 'Lovett Foundation', 'companyId': '777'}]}
    namesake = {'firstName': 'N', 'lastName': 'Name', 'currentPositions': [
        {'companyName': 'Cullinan Properties', 'companyId': '531094'},
        {'companyName': 'The Lovett Group', 'companyId': '999999'}]}
    sets = pulls.attribute(staff + [holding, namesake], two_pages)
    check("a Cullinan holding company (Cullinan's id) plus a Lovett foundation: Cullinan only",
          sorted(sets[4]), ['linkedin.com/company/cullinan-properties'])
    check("Cullinan by name and id, plus a namesake 'The Lovett Group' under another id: Cullinan only",
          sorted(sets[5]), ['linkedin.com/company/cullinan-properties'])
    alone = pulls.attribute([holding], two_pages)
    check('with no id learned, a side job\'s word is no claim: nobody', alone, [set()])
    ids = pulls.learn_ids([staff], two_pages)
    check('learn_ids: one id per page, the one its people carry',
          ids, {'531094': 'linkedin.com/company/cullinan-properties',
                '1711986': 'linkedin.com/company/the-lovett-group'})
    check('learned ids answer across runs: a run with only the holding item',
          pulls.attribute([holding], two_pages, ids), [{'linkedin.com/company/cullinan-properties'}])


# --------------------------------------------------------- the finder side


def single_answer(items_by_key: dict):
    def answer(payload: dict, n: int) -> dict:
        return {'items': items_by_key.get(key_of(payload), [])}
    return answer


def test_cache_hit_is_the_single_run() -> None:
    """The Lovett page: the batched run's 3 items, from the cache, give the
    very records its single X run gave (same people, the same day)."""
    lovett = next(a for a in PROBE['accounts'] if 'lovett' in a['linkedin'])
    acct = lambda: account(lovett['domain'], lovett['name'], lovett['linkedin'])  # noqa: E731
    single_items = PROBE['single'][lovett['linkedin']]['items']
    sets = pulls.attribute(PROBE['items'], probe_pages())
    batched = [i for i, s in zip(PROBE['items'], sets) if pulls.company_key(lovett['linkedin']) in s]
    tmp = tempfile.mkdtemp()
    try:
        cfg = enabled()
        led1, st1 = find_stage()
        fake1 = FakeApify(single_answer({'X': single_items}))
        single, status1 = pulls.run_pulls([acct()], st1, apify=fake1, config=cfg,
                                          budget=Budget(1.0, UNIT), cache_dir=tmp)
        eid, ent = entry(lovett['linkedin'], 'X', batched, 0.0123)
        write_cache(tmp, {eid: ent})
        led2, st2 = find_stage()
        fake2 = FakeApify(single_answer({}))
        budget = Budget(1.0, UNIT)
        hit, status2 = pulls.run_pulls([acct()], st2, apify=fake2, config=cfg, budget=budget,
                                       cache_dir=tmp)
        key = lambda r: (r.last_name, r.first_name)  # noqa: E731
        check('the same records as the single run, field for field',
              record_view(sorted(hit, key=key)), record_view(sorted(single, key=key)))
        check('the same statuses', status2, status1)
        check('X was not run; the other four pulls were',
              sorted(key_of(c['input']) for c in fake2.calls), ['A', 'E', 'L', 'O'])
        check('X charges nothing (the prepull report carries it); the four singles $0.02 each',
              round(budget.spent_usd, 6), round(4 * 0.02, 6))
        detail = [f['detail'] for f in stage_dict(led2)['flags'] if f['reason'] == 'linkedin:cached']
        check('the share is still shown, for reading', detail,
              [f'run batch1 fetched {ent["fetched_at"]}, share $0.0123 on the prepull report'])
        cached = [(f['id'], f['reason']) for f in stage_dict(led2)['flags']]
        check('flagged linkedin:cached on the X row', cached,
              [(f'pull:{lovett["domain"]}:X', 'linkedin:cached')])
        check('the ledger balances', led2.balanced(), True)
    finally:
        shutil.rmtree(tmp)


def test_cache_miss_is_unchanged() -> None:
    """A miss (another page cached), batching on or off, runs exactly as
    today: the same inputs, records and charges."""
    tmp = tempfile.mkdtemp()
    try:
        items = {'E': [person('Ann', 'Able', 'Alpha Property Management', 'CEO')],
                 'X': [person('Bob', 'Best', 'Alpha Property Management')]}
        eid, ent = entry('https://www.linkedin.com/company/some-other-firm', 'E', [], 0.01)
        write_cache(tmp, {eid: ent})
        out = []
        for cfg in (CONFIG, enabled()):
            led, st = find_stage()
            fake = FakeApify(single_answer(items))
            budget = Budget(1.0, UNIT)
            recs, status = pulls.run_pulls(
                [account('alpha.com', 'Alpha Property Management',
                         'https://www.linkedin.com/company/alpha-pm')],
                st, apify=fake, config=cfg, budget=budget, cache_dir=tmp)
            stages = [{k: v for k, v in st.items() if k != 'seconds'} for st in led.to_dict()]  # wall time
            out.append((sorted(json.dumps(c['input'], sort_keys=True) for c in fake.calls),
                        record_view(recs), status, round(budget.spent_usd, 6), stages))
        check('batching on with a miss == batching off', out[1], out[0])
        check('five single runs, one_by_one', [len(out[0][0]), all('one_by_one' in c for c in out[0][0])],
              [5, True])
    finally:
        shutil.rmtree(tmp)


def test_cache_entry_rules() -> None:
    url = 'https://www.linkedin.com/company/alpha-pm'
    item = [person('Ann', 'Able', 'Alpha Property Management', 'CEO')]

    def e_status(cfg: dict, entries_files: list, apify=None) -> tuple[str, int]:
        tmp = tempfile.mkdtemp()
        try:
            for i, body in enumerate(entries_files):
                with open(os.path.join(tmp, f'{DAY}-f{i}-pulls.json'), 'w') as f:
                    f.write(body if isinstance(body, str) else json.dumps(body))
            led, st = find_stage()
            fake = apify or FakeApify(single_answer({}))
            pulls.run_pulls([account('alpha.com', 'Alpha Property Management', url)], st,
                            apify=fake, config=cfg, budget=Budget(1.0, UNIT), cache_dir=tmp)
            cached = [f for f in stage_dict(led)['flags'] if f['reason'] == 'linkedin:cached']
            return ('hit' if cached else 'miss'), len(getattr(fake, 'calls', []))
        finally:
            shutil.rmtree(tmp)

    fresh = {'entries': dict([entry(url, 'E', item, 0.01)])}
    stale = {'entries': dict([entry(url, 'E', item, 0.01, fetched=NOW - timedelta(days=4))])}
    changed = enabled()
    changed['persona_pulls']['pulls']['E']['seniorityLevelIds'] = ['310']
    check('a fresh matching entry is a hit (4 singles left)', e_status(enabled(), [fresh]), ('hit', 4))
    check('older than ttl_days: a miss', e_status(enabled(), [stale]), ('miss', 5))
    check('made under other filters: a miss', e_status(changed, [fresh]), ('miss', 5))
    check('a corrupt file beside a good one is skipped, the good one still hits',
          e_status(enabled(), ['{"entries": {', fresh]), ('hit', 4))
    bad = {'entries': {next(iter(fresh['entries'])): {**fresh['entries'][next(iter(fresh['entries']))],
                                                       'items': 'oops'}}}
    check('an entry not shaped like one is skipped', e_status(enabled(), [bad]), ('miss', 5))
    tmp = tempfile.mkdtemp()
    try:
        with open(os.path.join(tmp, f'{DAY}-x-pulls.json.tmp'), 'w') as f:
            json.dump(fresh, f)
        check('a cache still being written aside is never read', pulls.load_cache(tmp, ttl_days=3), {})
    finally:
        shutil.rmtree(tmp)
    # the repeat-search cache (2026-10-14): read whatever batching says
    check('batching off: the cache is still read', e_status(CONFIG, [fresh]), ('hit', 4))

    class Replay(FakeApify):
        takes_max_charge = False

        def run_actor(self, actor, input, *, timeout_s=None):
            return super().run_actor(actor, input, timeout_s=timeout_s)
    check('a replay / stand-in client is never answered from live data',
          e_status(enabled(), [fresh], Replay(single_answer({}))), ('miss', 5))


def test_empty_and_over_cap_hits() -> None:
    url = 'https://www.linkedin.com/company/alpha-pm'
    tmp = tempfile.mkdtemp()
    try:
        twenty = [person(f'P{i}', 'Exec', 'Alpha Property Management', 'CEO') for i in range(20)]
        e1, x1 = entry(url, 'O', [], 0.002)
        e2, x2 = entry(url, 'E', twenty, 0.06)
        write_cache(tmp, {e1: x1, e2: x2})
        led, st = find_stage()
        recs, status = pulls.run_pulls([account('alpha.com', 'Alpha', url)], st,
                                       apify=FakeApify(single_answer({})), config=enabled(),
                                       budget=Budget(1.0, UNIT), cache_dir=tmp)
        check('an empty entry answers linkedin:empty, as the single run would',
              status['alpha.com']['O'], 'linkedin:empty')
        check('20 cached executives give the single run\'s 15',
              sum(1 for r in recs if 'E' in r.pulls), 15)
        got = sorted((f['id'], f['reason']) for f in stage_dict(led)['flags'])
        check('both cached, E capped like a full single run', got,
              [('pull:alpha.com:E', 'linkedin:cached'), ('pull:alpha.com:E', 'linkedin:capped'),
               ('pull:alpha.com:O', 'linkedin:cached')])
    finally:
        shutil.rmtree(tmp)


# ------------------------------------------------------------ the command


def test_disabled_is_a_noop() -> None:
    tmp = tempfile.mkdtemp()
    try:
        code, report = prepull_mod.prepull(list_path=write_list(tmp, ['alpha.com']), label='t',
                                           runs_directory=tmp, clients={'attio': Boom(),
                                                                        'apify': Boom()})
        check('batching off: exit 0, no report, nothing written',
              (code, report, sorted(os.listdir(tmp))), (0, {}, ['2026-10-14-t-find.txt']))
        check('the CLI says the same', cli.main(['prepull', '--list', write_list(tmp, ['a.com']),
                                                 '--label', 't', '--runs-dir', tmp]), 0)
        check('still nothing written', sorted(os.listdir(tmp)), ['2026-10-14-t-find.txt'])
    finally:
        shutil.rmtree(tmp)


def test_prepull_end_to_end() -> None:
    """alpha has people in every pull, beta only executives, gamma nobody;
    numeric, nolink and missing never reach a run. A is listed in keys and
    still never batched."""
    tmp = tempfile.mkdtemp()
    try:
        cfg = enabled(keys=['E', 'L', 'A', 'O', 'X'])
        people = {('alpha-pm', k): 2 for k in 'ELOX'}
        people[('beta-homes', 'E')] = 1
        fake = FakeApify(by_company(people))
        code, report = run_prepull(tmp, cfg, fake)
        check('exit 0, balanced', (code, report['balanced']), (0, True))
        check('one run per batched pull, never A', sorted(key_of(c['input']) for c in fake.calls),
              ['E', 'L', 'O', 'X'])
        pages = ['https://www.linkedin.com/company/alpha-pm',
                 'https://www.linkedin.com/company/beta-homes',
                 'https://www.linkedin.com/company/gamma-realty']
        check('each run: the three batchable pages, all_at_once, total caps, ceiling = worst case',
              sorted((key_of(c['input']), c['input']['companies'] == pages,
                      c['input']['companyBatchMode'], c['input']['maxItems'], c['max_charge_usd'])
                     for c in fake.calls),
              [('E', True, 'all_at_once', 45, 0.1325), ('L', True, 'all_at_once', 30, 0.095),
               ('O', True, 'all_at_once', 45, 0.1325), ('X', True, 'all_at_once', 150, 0.395)])
        got = rows(report)
        check('stops: gamma no_items, numeric never batched, no page, not in Attio',
              got, {**{f'pull:gamma.com:{k}': 'prepull:no_items' for k in 'ELOX'},
                    **{f'pull:numeric.com:{k}': 'prepull:numeric_company_id' for k in 'ELOX'},
                    **{f'pull:nolink.com:{k}': 'prepull:no_company_linkedin' for k in 'ELOX'},
                    **{f'pull:missing.com:{k}': 'prepull:not_in_attio' for k in 'ELOX'}})
        cache = cache_of(report)
        check('entries: alpha 4, beta 4 (its empty L/O/X are answers the batch proved)',
              sorted((e['company'].rsplit('/', 1)[-1], e['key'], len(e['items']))
                     for e in cache['entries'].values()),
              [('alpha-pm', k, 2) for k in 'ELOX'] + [('beta-homes', 'E', 1)]
              + [('beta-homes', k, 0) for k in 'LOX'])
        check('the cache file is named for the label', os.path.basename(report['report']['cache']),
              f'{DAY}-t-prepull-pulls.jsonl')
        check('no _meta kept in cached items',
              any('_meta' in i for e in cache['entries'].values() for i in e['items']), False)
        cost = report['cost']
        billed = round(sum(0.02 + n * 0.0025 for n in (3, 2, 2, 2)), 6)
        check('billed is what the four runs cost', cost['billed_usd'], billed)
        check('the whole bill is on this report', cost['total_usd'], billed)
        check('allocated is the entries\' shares, for reading',
              round(sum(e['usd'] for e in cache['entries'].values()), 6), cost['allocated_usd'])
        check('apify_usd mirrors total_usd (daily review sums it)', cost['apify_usd'],
              cost['total_usd'])

        # the finder side: alpha's four batched pulls come from the cache, A runs singly
        led, st = find_stage()
        single = FakeApify(single_answer({}))
        budget = Budget(0.5, UNIT)
        recs, status = pulls.run_pulls(
            [account('alpha.com', 'Alpha Property Management',
                     'https://www.linkedin.com/company/alpha-pm')],
            st, apify=single, config=cfg, budget=budget, cache_dir=tmp)
        check('only A ran singly', [key_of(c['input']) for c in single.calls], ['A'])
        check('8 people from the cache', len(recs), 8)
        check('alpha is charged only the A single: its four cached pulls are on the prepull report',
              round(budget.spent_usd, 6), 0.02)
        check('the report and its cache sit together, nothing left aside',
              sorted(os.listdir(tmp)), sorted(['2026-10-14-t-find.txt', f'{DAY}-t-prepull-pulls.jsonl',
                                               f'{DAY}-t-prepull.json']))

        # a second prepull on the same list pays for nothing: alpha and beta
        # are cached, gamma would be alone in its runs
        again = FakeApify(by_company(people))
        code2, report2 = run_prepull(tmp, cfg, again)
        check('second run: no Apify call, alpha and beta already_cached, gamma single_page',
              (code2, len(again.calls), report2['report']['cache'], report2['cost']['billed_usd'],
               {k: v for k, v in report2['report']['guards'].items()
                if k in ('prepull:already_cached', 'prepull:single_page')}),
              (0, 0, None, 0.0, {'prepull:already_cached': 8, 'prepull:single_page': 4}))
    finally:
        shutil.rmtree(tmp)


def test_run_guards() -> None:
    """E fails, L charges no start fee, O fills its total cap, X reaches its
    ceiling: no entry anywhere, every account searched singly."""
    tmp = tempfile.mkdtemp()
    try:
        def answer(payload: dict, n: int) -> dict:
            key = key_of(payload)
            alpha = [person(f'P{i}', 'A', 'Alpha Property Management') for i in range(2)]
            if key == 'E':
                return {'status': 'FAILED', 'items': [], 'error': 'boom'}
            if key == 'L':
                return {'items': alpha, 'events': {'actor-start': 0, 'short-profile': 2}}
            if key == 'O':
                return {'items': [person(f'P{i}', 'O', 'Alpha Property Management')
                                  for i in range(payload['maxItems'])]}
            return {'items': alpha, 'usd': round(0.02 + payload['maxItems'] * 0.0025, 6)}
        code, report = run_prepull(tmp, enabled(), FakeApify(answer),
                                   domains=['alpha.com', 'beta.com'])
        got = rows(report)
        check('each guard stops its pull for every page of the run',
              got, {**{f'pull:{d}:E': 'prepull:run_failed' for d in ('alpha.com', 'beta.com')},
                    **{f'pull:{d}:L': 'prepull:no_start_fee' for d in ('alpha.com', 'beta.com')},
                    **{f'pull:{d}:O': 'prepull:capped' for d in ('alpha.com', 'beta.com')},
                    **{f'pull:{d}:X': 'prepull:ceiling' for d in ('alpha.com', 'beta.com')}})
        check('no cache written, the whole bill stays on this report',
              (report['report']['cache'], report['cost']['allocated_usd'],
               report['cost']['total_usd'] == report['cost']['billed_usd']), (None, 0.0, True))
        check('counts per guard', report['report']['guards'],
              {'prepull:capped': 2, 'prepull:ceiling': 2, 'prepull:no_start_fee': 2,
               'prepull:run_failed': 2})
    finally:
        shutil.rmtree(tmp)


def test_bad_slug_rerun() -> None:
    """The real not-found log line names gamma's slug on every first run;
    each is done once more without gamma, which stops slug_not_found."""
    tmp = tempfile.mkdtemp()
    try:
        log = PROBE['bad_slug_log'].replace('rpm-group', 'gamma-realty')
        check('the fixture log is the real one', 'not found by slug: rpm-group.' in PROBE['bad_slug_log'],
              True)
        logs = {}

        def answer(payload: dict, n: int) -> dict:
            if any('gamma-realty' in u for u in payload['companies']):
                logs[f'run{n}'] = log
                return {'items': [], 'events': {'actor-start': 0, 'short-profile': 0}, 'usd': 0.0}
            return by_company({(p, k): 1 for k in 'ELOX' for p in ('alpha-pm', 'beta-homes')})(
                payload, n)
        fake = FakeApify(answer)
        code, report = run_prepull(tmp, enabled(), fake, domains=['alpha.com', 'beta.com', 'gamma.com'],
                                   logs=logs)
        firsts = [c for c in fake.calls if any('gamma' in u for u in c['input']['companies'])]
        seconds = [c for c in fake.calls if c not in firsts]
        check('4 first runs with gamma, 4 re-runs without it', (len(firsts), len(seconds)), (4, 4))
        check('the re-runs are alpha and beta only, their caps re-sized',
              {(tuple(u.rsplit('/', 1)[-1] for u in c['input']['companies']),
                c['input']['maxItems'] == 2 * pulls.company_cap(key_of(c['input']), CONFIG))
               for c in seconds}, {(('alpha-pm', 'beta-homes'), True)})
        check('gamma stops slug_not_found; alpha and beta pass',
              rows(report), {f'pull:gamma.com:{k}': 'prepull:slug_not_found' for k in 'ELOX'})
        check('their rows say they came from the re-run',
              sorted({r for _, r in flags(report)}), ['prepull:rerun'])

        # a not-found line naming none of the run's pages: nobody in it is trusted
        tmp2 = tempfile.mkdtemp()
        try:
            other = PROBE['bad_slug_log']
            logs2 = {}

            def answer2(payload: dict, n: int) -> dict:
                logs2[f'run{n}'] = other
                return by_company({('alpha-pm', k): 1 for k in 'ELOX'})(payload, n)
            fake2 = FakeApify(answer2)
            _, report2 = run_prepull(tmp2, enabled(), fake2, domains=['alpha.com', 'beta.com'],
                                     logs=logs2)
            check('unknown slug: no re-run, every row slug_unknown',
                  (len(fake2.calls), set(rows(report2).values())), (4, {'prepull:slug_unknown'}))
        finally:
            shutil.rmtree(tmp2)
    finally:
        shutil.rmtree(tmp)


def test_cost_shares() -> None:
    """One run, two pages: start fee split evenly, profiles by item. An item
    nobody can claim stops the whole run: it may be one page's executive."""
    alpha = [person(f'A{i}', 'X', 'Alpha Property Management') for i in range(1, 4)]

    def answer_with(extra: list):
        def answer(payload: dict, n: int) -> dict:
            if key_of(payload) != 'E':
                return {'items': []}
            return {'items': alpha + [person('B1', 'X', 'Beta Homes')] + extra}
        return answer
    tmp = tempfile.mkdtemp()
    try:
        _, report = run_prepull(tmp, enabled(keys=['E']), FakeApify(answer_with([])),
                                domains=['alpha.com', 'beta.com'])
        shares = {e['company'].rsplit('/', 1)[-1]: e['usd'] for e in cache_of(report)['entries'].values()}
        check('alpha 0.01 + 3 x 0.0025, beta 0.01 + 0.0025', shares,
              {'alpha-pm': 0.0175, 'beta-homes': 0.0125})
        check('billed 0.03, all of it on the report, all of it allocated',
              (report['cost']['billed_usd'], report['cost']['total_usd'], report['cost']['allocated_usd']),
              (0.03, 0.03, 0.03))
    finally:
        shutil.rmtree(tmp)
    tmp = tempfile.mkdtemp()
    try:
        _, report = run_prepull(tmp, enabled(keys=['E']),
                                FakeApify(answer_with([person('Z1', 'X', 'Somebody Else Entirely')])),
                                domains=['alpha.com', 'beta.com'])
        check('an unclaimed item: no entry, both pages searched singly, the bill on the report',
              (rows(report), report['report']['cache'], report['report']['unattributed_items'],
               report['cost']['total_usd']),
              ({'pull:alpha.com:E': 'prepull:unattributed', 'pull:beta.com:E': 'prepull:unattributed'},
               None, 1, 0.0325))
    finally:
        shutil.rmtree(tmp)


BRIDGE = ('bridgehomes.com', 'Bridge Homes', 'https://www.linkedin.com/company/bridgehomes')
CULLINAN = ('cullinan.com', 'Cullinan Properties', 'https://www.linkedin.com/company/cullinan-properties')


def test_unattributed_never_hides_an_executive() -> None:
    """Bridge Homes' only CEO lists 'GOAL Property Services, LLC' under
    Bridge's id 16201437 (the probe's Rick Noble). With a Bridge leasing
    manager in the L run carrying that id, the round learns it and the CEO
    is cached under E; with nobody to teach it, the E run is not cached at
    all and the finder searches E singly. Never an empty E entry."""
    ceo = person('Rick', 'Noble', 'GOAL Property Services, LLC', 'CEO', cid='16201437')
    cull_e = person('Pat', 'Cairns', 'Cullinan Properties', 'President', cid='531094')
    leasing = person('Lori', 'Weems', 'Bridge Homes', 'Leasing Manager', cid='16201437')
    cull_l = person('Kim', 'Johns', 'Cullinan Properties', 'Leasing Manager', cid='531094')

    def answer_with(l_items: list):
        def answer(payload: dict, n: int) -> dict:
            return {'items': {'E': [ceo, cull_e], 'L': l_items}.get(key_of(payload), [])}
        return answer
    records = [attio_record(*BRIDGE), attio_record(*CULLINAN)]
    tmp = tempfile.mkdtemp()
    try:
        _, report = run_prepull(tmp, enabled(), FakeApify(answer_with([leasing, cull_l])),
                                domains=['bridgehomes.com', 'cullinan.com'], records=records)
        e = {x['company'].rsplit('/', 1)[-1]: [i['lastName'] for i in x['items']]
             for x in cache_of(report)['entries'].values() if x['key'] == 'E'}
        check("the L run's evidence claims the CEO for Bridge under E", e,
              {'bridgehomes': ['Noble'], 'cullinan-properties': ['Cairns']})
        check('nobody unclaimed', report['report']['unattributed_items'], 0)
    finally:
        shutil.rmtree(tmp)
    tmp = tempfile.mkdtemp()
    try:
        _, report = run_prepull(tmp, enabled(), FakeApify(answer_with([cull_l])),
                                domains=['bridgehomes.com', 'cullinan.com'], records=records)
        got = rows(report)
        check('no evidence for the id: the E run is not cached for either page',
              {k: v for k, v in got.items() if k.endswith(':E')},
              {'pull:bridgehomes.com:E': 'prepull:unattributed', 'pull:cullinan.com:E': 'prepull:unattributed'})
        led, st = find_stage()
        single = FakeApify(single_answer({'E': [ceo]}))
        recs, status = pulls.run_pulls([account(*BRIDGE)], st, apify=single, config=enabled(),
                                       budget=Budget(0.5, UNIT), cache_dir=tmp)
        check('so the finder runs E singly and finds the CEO',
              ('E' in [key_of(c['input']) for c in single.calls], status['bridgehomes.com']['E'],
               [r.last_name for r in recs if 'E' in r.pulls]), (True, 'passed', ['Noble']))
    finally:
        shutil.rmtree(tmp)


def test_shared_page_and_retries_counted_once() -> None:
    """Two domains on one company page, a retry of one of them, and a page
    nobody reads: the finders charge nothing for cached pulls, so the
    reports together add up to what Apify billed, exactly once."""
    tmp = tempfile.mkdtemp()
    try:
        twin = ('alpha-homes.com', 'Alpha Property Management', 'https://www.linkedin.com/company/alpha-pm')
        records = [attio_record(*a) for a in ACCOUNTS] + [attio_record(*twin)]
        fake = FakeApify(by_company({(p, k): 1 for k in 'ELOX' for p in ('alpha-pm', 'beta-homes')}))
        _, report = run_prepull(tmp, enabled(), fake, domains=['alpha.com', 'alpha-homes.com', 'beta.com'],
                                records=records)
        finder_usd = 0.0
        for domain, name, url in (ACCOUNTS[0], twin, ACCOUNTS[0]):     # alpha.com twice: a retry
            budget = Budget(0.5, UNIT)
            led, st = find_stage()
            pulls.run_pulls([account(domain, name, url)], st, apify=FakeApify(single_answer({})),
                            config=enabled(), budget=budget, cache_dir=tmp)
            finder_usd += budget.spent_usd
        check('each finder pays only its A single; beta\'s entries were never read',
              round(finder_usd, 6), round(3 * 0.02, 6))
        check('the prepull report holds the batched bill once',
              (report['cost']['total_usd'], report['cost']['billed_usd']),
              (round(4 * (0.02 + 2 * 0.0025), 6), round(4 * (0.02 + 2 * 0.0025), 6)))
    finally:
        shutil.rmtree(tmp)


def test_budget_cap() -> None:
    tmp = tempfile.mkdtemp()
    try:
        fake = FakeApify(by_company({(p, k): 1 for k in 'ELOX' for p in ('alpha-pm', 'beta-homes')}))
        # worst cases for 2 pages: E $0.095, L $0.07, O $0.095, X $0.27; $0.17 fits E and L
        _, report = run_prepull(tmp, enabled(), fake, domains=['alpha.com', 'beta.com'],
                                cap_usd=0.17)
        check('runs past the cap are not started; their pulls run singly',
              (sorted(key_of(c['input']) for c in fake.calls), rows(report)),
              (['E', 'L'], {f'pull:{d}:{k}': 'prepull:budget_exceeded'
                            for d in ('alpha.com', 'beta.com') for k in 'OX'}))
        check('chunks are even, at most 10: 21 -> 7 7 7, 10 -> 10, 11 -> 6 5',
              [[len(c) for c in prepull_mod._chunks(list(range(n)), 10)] for n in (21, 10, 11)],
              [[7, 7, 7], [10], [6, 5]])
        tmp1 = tempfile.mkdtemp()
        try:
            lone = FakeApify(by_company({('alpha-pm', 'E'): 1}))
            _, report1 = run_prepull(tmp1, enabled(), lone, domains=['alpha.com'])
            check('a page alone in its run is left to its finder', (len(lone.calls),
                  set(rows(report1).values())), (0, {'prepull:single_page'}))
        finally:
            shutil.rmtree(tmp1)
    finally:
        shutil.rmtree(tmp)


def test_find_sh_line() -> None:
    """Batching is OFF (its live test failed recall, 2026-10-14) and find.sh
    does not call prepull (commit 495994e8): every account is searched by
    its own finder. A prepull line coming back means batching was switched
    on: re-check this test and `persona_pulls.batch` together."""
    path = os.path.join(_HERE, '..', '..', 'context', 'process', 'workflows', 'batch', 'find.sh')
    with open(path) as f:
        lines = [ln for ln in f.read().splitlines() if 'tools.finder prepull' in ln]
    check('find.sh runs no prepull while batching is off',
          (len(lines), load_config()['persona_pulls']['batch']['enabled']), (0, False))
    check('find.sh parses', subprocess.run(['bash', '-n', path]).returncode, 0)
    with open(path) as f:
        check('find.sh runs `tools.finder find` per account',
              'python3 -u -m tools.finder find --account' in f.read(), True)


def test_probe_through_prepull() -> None:
    """The probe's own X run, answered for the four batchable pages: the
    numeric page never goes in, Palladium (nobody) gets no entry, and the
    three others are cached with the people attribution gave them."""
    tmp = tempfile.mkdtemp()
    try:
        accts = PROBE['accounts']

        def answer(payload: dict, n: int) -> dict:
            if key_of(payload) != 'X':
                return {'items': []}
            return {'items': PROBE['items'], 'usd': PROBE['run']['usageTotalUsd'],
                    'events': PROBE['run']['chargedEventCounts'], 'run_id': PROBE['run']['id']}
        fake = FakeApify(answer)
        code, report = run_prepull(tmp, enabled(), fake, domains=[a['domain'] for a in accts],
                                   records=[attio_record(a['domain'], a['name'], a['linkedin'])
                                            for a in accts])
        check('exit 0; the numeric page is in no run',
              (code, any('83172963' in u for c in fake.calls for u in c['input']['companies'])),
              (0, False))
        got = rows(report)
        check('landmark never batched, palladium no_items',
              got, {**{f'pull:landmarknational.com:{k}': 'prepull:numeric_company_id' for k in 'ELOX'},
                    **{f'pull:palladiumres.com:{k}': 'prepull:no_items' for k in 'ELOX'}})
        x = {e['company'].rsplit('/', 1)[-1]: len(e['items'])
             for e in cache_of(report)['entries'].values() if e['key'] == 'X'}
        check('X entries: Cullinan 11, Bridge Homes 6, Lovett 3', x,
              {'cullinan-properties': 11, 'bridgehomes': 6, 'the-lovett-group': 3})
        cost = report['cost']
        check('billed: the probe\'s $0.07 plus three empty runs\' start fees',
              cost['billed_usd'], 0.13)
        check('the whole bill on the report; the cached shares are the rest of it less '
              "Palladium's quarter of each of the 4 start fees",
              (cost['total_usd'], abs(cost['billed_usd'] - cost['allocated_usd'] - 0.02) < 1e-5),
              (0.13, True))
    finally:
        shutil.rmtree(tmp)


def test_crash_still_reports() -> None:
    """A bug after the runs were paid for: the report is still written with
    the bill on it, no cache, exit 1."""
    tmp = tempfile.mkdtemp()
    saved = pulls.attribute
    try:
        def broken(*args, **kwargs):
            raise RuntimeError('attribution bug')
        pulls.attribute = broken
        fake = FakeApify(by_company({(p, k): 1 for k in 'ELOX' for p in ('alpha-pm', 'beta-homes')}))
        code, report = run_prepull(tmp, enabled(), fake, domains=['alpha.com', 'beta.com'])
        check('exit 1, the error named, the bill kept, no cache',
              (code, report['report']['error'], report['cost']['billed_usd'],
               report['report']['cache']),
              (1, 'RuntimeError: attribution bug', round(4 * (0.02 + 2 * 0.0025), 6), None))
        check('the report file is on disk', os.path.exists(os.path.join(tmp, f'{DAY}-t-prepull.json')),
              True)
    finally:
        pulls.attribute = saved
        shutil.rmtree(tmp)


def test_keys_follow_active() -> None:
    """prepull batches only keys `find` runs (`persona_pulls.active`): with
    the shipped `active` ["M"] and `batch.keys` the five, none is left, so it
    exits 2 before any Attio read or Apify run (an entry for E, L, O or X
    would be paid for and never read). On the rollback only the active
    batch keys run."""
    tmp = tempfile.mkdtemp()
    try:
        shipped = copy.deepcopy(load_config())
        shipped['persona_pulls']['batch'] = {**shipped['persona_pulls']['batch'], 'enabled': True}
        check('shipped config: active is M, batch keys the five',
              (shipped['persona_pulls']['active'], shipped['persona_pulls']['batch']['keys']),
              (['M'], ['E', 'L', 'O', 'X']))
        boom = Boom()
        code, report = run_prepull(tmp, shipped, boom, records=[])
        check('no active batch key: exit 2, no report, nothing written',
              (code, report, sorted(os.listdir(tmp))), (2, {}, ['2026-10-14-t-find.txt']))
        bad = copy.deepcopy(shipped)
        bad['persona_pulls']['active'] = ['Q']
        code, report = run_prepull(tmp, bad, boom, records=[])
        check('a bad active list: exit 2 before any spend', (code, report), (2, {}))
        some = enabled(keys=['E', 'L', 'O', 'X'])
        some['persona_pulls']['active'] = ['E', 'A']
        fake = FakeApify(by_company({('alpha-pm', 'E'): 1, ('beta-homes', 'E'): 1}))
        code, report = run_prepull(tmp, some, fake)
        check('only the active batch keys run (E; A never batches)',
              (code, sorted({key_of(c['input']) for c in fake.calls}), report['report']['keys']),
              (0, ['E'], ['E']))
    finally:
        shutil.rmtree(tmp)


TESTS = (test_batched_input_shape, test_attribution_of_the_probe, test_attribution_refuses_guesses,
         test_cache_hit_is_the_single_run, test_cache_miss_is_unchanged, test_cache_entry_rules,
         test_empty_and_over_cap_hits, test_disabled_is_a_noop, test_prepull_end_to_end,
         test_run_guards, test_bad_slug_rerun, test_cost_shares, test_unattributed_never_hides_an_executive,
         test_shared_page_and_retries_counted_once, test_budget_cap,
         test_find_sh_line, test_probe_through_prepull, test_crash_still_reports,
         test_keys_follow_active)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 — a crash is a failure, keep going
            import traceback
            FAILURES.append(f'{fn.__name__} raised {type(e).__name__}: {e}\n{traceback.format_exc()}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILED\n')
        for f in FAILURES:
            print(f'  - {f}\n')
        return 1
    print(f'all {len(TESTS)} prepull tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
