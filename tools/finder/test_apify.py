"""
Tests for what an Apify run really costs (2026-10-14 audit, probe run
KzLvTtTmiAMs1mcum): the client waits for a finished run's bill to land and
prices it from its charged events, every run starts with a hard ceiling
(`maxTotalChargeUsd`), and every finder charge site charges the run's real
cost, falling back to a true-price floor only when Apify reported nothing.
Stdlib only, no network:

    python3 -m tools.finder.test_apify
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import threading
import urllib.request


def _no_network(*args, **kwargs):
    raise AssertionError('network call in test')


urllib.request.urlopen = _no_network  # every test below must stay off the network

from ..ingest.ledger import Ledger  # noqa: E402
from . import apify as apify_mod  # noqa: E402
from . import presence  # noqa: E402
from .apify import (DEFAULT_CEILING_USD, MIN_CEILING_USD, ApifyClient, ApifyError,  # noqa: E402
                    charge_ceiling, run_cost)
from .budget import Budget  # noqa: E402
from .config import load as load_config  # noqa: E402
from .convention import apply_convention, probe_catch_all  # noqa: E402
from .models import Account, ApifyRun, Person  # noqa: E402
from .pulls import LEGACY_KEYS, pull_key_for_input, run_pulls  # noqa: E402
from .reasons import FIND_FLAGS, FIND_REASONS, FLAGS, REASONS  # noqa: E402
from .verify import verify  # noqa: E402

FAILURES: list[str] = []
CONFIG = load_config()
UNIT = CONFIG['unit_cost_usd']
# the rollback: the five pulls of 2026-10-12 (`persona_pulls.active`)
LEGACY = load_config()
LEGACY['persona_pulls']['active'] = list(LEGACY_KEYS)
PULL_KEYS = LEGACY_KEYS


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ------------------------------------------------------------ the client

# The company-employees actor's prices as its runs carry them (10-14).
PRICES = {'pricingModel': 'PAY_PER_EVENT', 'pricingPerEvent': {'actorChargeEvents': {
    'short-profile': {'eventPriceUsd': 0.0025}, 'full-profile': {'eventPriceUsd': 0.006},
    'actor-start': {'eventPriceUsd': 0.02}}}}


def run(status: str, usd: float = 0, start: int = 0, profiles: int = 0) -> dict:
    return {'id': 'run1', 'defaultDatasetId': 'ds1', 'status': status, 'usageTotalUsd': usd,
            'chargedEventCounts': {'short-profile': profiles, 'full-profile': 0,
                                   'actor-start': start},
            'pricingInfo': PRICES}


# The probe's own reads: the run reads SUCCEEDED at $0 with every event at
# 0, the events land a few seconds later, the dollar total after that.
PROBE = [run('READY'), run('RUNNING'), run('SUCCEEDED'),
         run('SUCCEEDED', 0, 1, 20), run('SUCCEEDED', 0.07, 1, 20), run('SUCCEEDED', 0.07, 1, 20)]


class ScriptedClient(ApifyClient):
    """`_request` from a script: the POST answers the first run read, each
    GET of the run the next one (the last repeats; an exception in the
    script is raised), the dataset GET `items`. No sleeping."""

    def __init__(self, reads: list, items: list | None = None, **kw) -> None:
        super().__init__('test-token', poll_s=0, settle_poll_s=0, **kw)
        self.reads = list(reads)
        self.items = list(items or [])
        self.calls: list[tuple[str, str]] = []

    def _request(self, method: str, path: str, body=None, *, retries: int = 5):
        self.calls.append((method, path))
        if path.startswith('/datasets/'):
            return self.items
        answer = self.reads.pop(0) if len(self.reads) > 1 else self.reads[0]
        if isinstance(answer, Exception):
            raise answer
        return {'data': answer}

    def run_reads(self) -> int:
        return sum(1 for m, p in self.calls if m == 'GET' and p.startswith('/actor-runs/'))


def test_waits_for_the_bill() -> None:
    items = [{'firstName': f'P{i}'} for i in range(20)]
    client = ScriptedClient(PROBE, items)
    got = client.run_actor('harvestapi/linkedin-company-employees', {'companies': ['x']},
                           max_charge_usd=0.45)
    check('the first terminal read said $0', (PROBE[2]['status'], PROBE[2]['usageTotalUsd']),
          ('SUCCEEDED', 0))
    check('settled run: SUCCEEDED, $0.07 from 1 start + 20 short profiles',
          (got.status, got.usd, len(got.items)), ('SUCCEEDED', 0.07, 20))
    check('the events ride on the run',
          got.events, {'short-profile': 20, 'full-profile': 0, 'actor-start': 1})
    check('priced from its events, so read until they stood still, not the total: '
          '2 polls + 2 settle reads', client.run_reads(), 4)
    check('the ceiling is sent on the start, owner separator translated', client.calls[0],
          ('POST', '/acts/harvestapi~linkedin-company-employees/runs?maxTotalChargeUsd=0.4500'))


def test_settle_waits_only_for_what_prices_the_run() -> None:
    flat = run('SUCCEEDED', 0, 1, 20)
    check('event-priced: settled once the events stand still, total still $0',
          (apify_mod._settled(flat, None), apify_mod._settled(flat, (flat['chargedEventCounts'], 0.0))),
          (False, True))
    moved = run('SUCCEEDED', 0, 1, 12)
    check('event-priced: events still moving is not settled',
          apify_mod._settled(flat, (moved['chargedEventCounts'], 0.0)), False)
    tiered = run('SUCCEEDED', 0, 1, 20)
    tiered['pricingInfo'] = {'pricingModel': 'PAY_PER_EVENT', 'pricingPerEvent': {
        'actorChargeEvents': {'short-profile': {'eventTieredPricingUsd': {}},
                              'actor-start': {'eventPriceUsd': 0.02}}}}
    check('priced from usageTotalUsd: still waits for the total',
          apify_mod._settled(tiered, (tiered['chargedEventCounts'], 0.0)), False)
    tiered['usageTotalUsd'] = 0.09
    check('and settles once it shows and stands still',
          apify_mod._settled(tiered, (tiered['chargedEventCounts'], 0.09)), True)
    nothing = run('SUCCEEDED')
    check('a run with no charge showing never settles early',
          apify_mod._settled(nothing, (nothing['chargedEventCounts'], 0.0)), False)


def test_cost_from_events_when_the_total_lags() -> None:
    client = ScriptedClient([run('SUCCEEDED'), run('SUCCEEDED', 0, 1, 3)], settle_s=0.05)
    got = client.run_actor('a~b', {})
    check('events landed, the total never did: priced from the events',
          (got.usd, got.events['short-profile']), (round(0.02 + 3 * 0.0025, 6), 3))


def test_run_cost() -> None:
    check('events x prices beat a stale usageTotalUsd',
          run_cost(run('SUCCEEDED', 0.02, 1, 20))[0], 0.07)
    plain = {'usageTotalUsd': 0.31, 'chargedEventCounts': {}}
    check('not pay-per-event: usageTotalUsd', run_cost(plain), (0.31, {}))
    tiered = run('SUCCEEDED', 0.09, 1, 20)
    tiered['pricingInfo'] = {'pricingModel': 'PAY_PER_EVENT', 'pricingPerEvent': {
        'actorChargeEvents': {'short-profile': {'eventTieredPricingUsd': {}},
                              'actor-start': {'eventPriceUsd': 0.02}}}}
    check('a charged event with no flat price: usageTotalUsd', run_cost(tiered)[0], 0.09)
    check('nothing at all is $0', run_cost({}), (0.0, {}))


def test_ceiling() -> None:
    for given, want in ((None, DEFAULT_CEILING_USD), (0.01, MIN_CEILING_USD), (-1.0, 0.05),
                        (30, 30.0)):
        client = ScriptedClient([run('SUCCEEDED', 0.02, 1)])
        client.run_actor('a~b', {}, max_charge_usd=given)
        check(f'ceiling {given} -> maxTotalChargeUsd {want}', client.calls[0][1],
              f'/acts/a~b/runs?maxTotalChargeUsd={want:.4f}')
    check('never unlimited: the default is bounded', 0 < DEFAULT_CEILING_USD <= 5, True)

    class Plain:
        def run_actor(self, actor, input, *, timeout_s=None):
            raise AssertionError('not called')
    check('a stand-in without the argument gets no ceiling', charge_ceiling(Plain(), None), {})
    budget = Budget(0.5, UNIT)
    budget.charge('persona_profile', usd=0.12)
    check('the real client gets what is left of the budget',
          charge_ceiling(ScriptedClient([run('SUCCEEDED')]), budget),
          {'max_charge_usd': 0.38})


def test_free_failed_and_broken_runs() -> None:
    client = ScriptedClient([run('SUCCEEDED')], settle_s=0.05)
    got = client.run_actor('a~b', {})
    check('a run that charged nothing (bad slug) waits the window, reports $0',
          (got.status, got.usd, got.items), ('SUCCEEDED', 0.0, []))
    check('and read the run more than once', client.run_reads() > 1, True)

    failed = ScriptedClient([run('RUNNING'), run('FAILED', 0, 1), run('FAILED', 0.02, 1),
                             run('FAILED', 0.02, 1)])
    got = failed.run_actor('a~b', {})
    check('a FAILED run is settled too: its start fee is billed',
          (got.status, got.usd, got.error), ('FAILED', 0.02, 'run ended FAILED'))

    broken = ScriptedClient([run('SUCCEEDED'), run('SUCCEEDED', 0.07, 1, 20),
                             ApifyError('GET -> 503')])
    got = broken.run_actor('a~b', {})
    check('a transport failure while settling keeps the last read, never raises',
          (got.status, got.usd), ('SUCCEEDED', 0.07))

    class NoStart(ScriptedClient):
        def _request(self, method, path, body=None, *, retries=5):
            raise ApifyError('POST -> 500')
    got = NoStart([run('READY')]).run_actor('a~b', {})
    check('a start that never happened: ERROR at $0', (got.status, got.usd), ('ERROR', 0.0))
    check('and no floor: a run never created billed nothing (2026-10-14 review)',
          (got.run_id, got.billed_or(0.02)), (None, 0.0))
    check('a run that exists but reported nothing still floors',
          [ApifyRun(actor='x', status='FAILED', items=[], usd=0.0, run_id='r1').billed_or(0.02),
           ApifyRun(actor='x', status='SUCCEEDED', items=[], usd=0.0).billed_or(0.02),
           ApifyRun(actor='x', status='ERROR', items=[], usd=0.013, run_id=None).billed_or(0.02)],
          [0.02, 0.02, 0.013])

    slow = ScriptedClient([run('RUNNING')])
    got = slow.run_actor('a~b', {}, timeout_s=-1)
    check('our own poll timeout: TIMED-OUT, $0 known (the caller floors it)',
          (got.status, got.usd, slow.run_reads()), ('TIMED-OUT', 0.0, 0))


# ------------------------------------------------------- the charge sites


def test_true_prices() -> None:
    want = {'persona_profile': 0.0025, 'persona_pull_run': 0.02, 'verify': 0.002,
            'catch_all_probe': 0.002, 'verify_run': 0.00005, 'presence_profile': 0.004,
            'presence_post': 0.00175, 'presence_post_none': 0.001, 'presence_post_run': 0.00005,
            'presence_comment': 0.002}
    check('unit costs are the prices the runs carry (2026-10-14)',
          {k: UNIT.get(k) for k in want}, want)


class BilledApify:
    """The real client's shape at a charge site: takes a ceiling, answers
    each call through `answer(actor, input) -> ApifyRun`, and logs the
    ceiling it was given. Thread-safe: the pulls run concurrently."""

    takes_max_charge = True

    def __init__(self, answer) -> None:
        self.answer = answer
        self.calls: list[tuple[str, dict, float | None]] = []
        self._lock = threading.Lock()

    def run_actor(self, actor, input, *, timeout_s=None, max_charge_usd=None) -> ApifyRun:
        with self._lock:
            self.calls.append((actor, input, max_charge_usd))
        return self.answer(actor, input)


def _account(domain: str) -> Account:
    return Account(record_id=f'rec-{domain}', name='Alpha', domain=domain,
                   linkedin='https://www.linkedin.com/company/alpha-pm', employee_range=None,
                   sub_niche=[], sweep_state=None, catch_all=None, email_convention=None)


def test_pulls_charge_the_run() -> None:
    def answer(actor, input):
        key = pull_key_for_input(input, CONFIG)
        people = [{'firstName': f'{key}{i}', 'lastName': 'X'}
                  for i in range({'E': 3, 'L': 2}.get(key, 0))]
        if key == 'L':   # Apify reported nothing: the floor
            return ApifyRun(actor=actor, status='SUCCEEDED', items=people, usd=0.0)
        return ApifyRun(actor=actor, status='SUCCEEDED', items=people,
                        usd=0.05 if key == 'E' else 0.02)
    apify = BilledApify(answer)
    budget = Budget(0.5, UNIT)
    led = Ledger('finder-find', FIND_REASONS, FIND_FLAGS)
    run_pulls([_account('alpha-pm.com')], led.stage('linkedin'), apify=apify, config=LEGACY,
              budget=budget)
    check('every pull started with the budget left as its ceiling',
          sorted(c[2] for c in apify.calls), [0.5] * len(PULL_KEYS))
    check('E reported $0.05, L floored at 2 x $0.0025 + $0.02, three empties $0.02 each',
          round(budget.spent_usd, 6), round(0.05 + (2 * 0.0025 + 0.02) + 3 * 0.02, 6))

    class Fixture:   # a stand-in that predates the argument still works
        def run_actor(self, actor, input, *, timeout_s=None):
            return ApifyRun(actor=actor, status='SUCCEEDED', items=[], usd=0.0)
    budget = Budget(0.5, UNIT)
    run_pulls([_account('alpha-pm.com')], Ledger('finder-find', FIND_REASONS, FIND_FLAGS)
              .stage('linkedin'), apify=Fixture(), config=LEGACY, budget=budget)
    check('no ceiling for a fixture, and the floor is the start fee per run',
          round(budget.spent_usd, 6), round(len(PULL_KEYS) * 0.02, 6))

    # the merged search: one run, one start fee, its bill as reported
    def merged(actor, input):
        people = [{'firstName': f'P{i}', 'lastName': 'X'} for i in range(20)]
        return ApifyRun(actor=actor, status='SUCCEEDED', items=people, usd=0.07, run_id='m1')
    apify = BilledApify(merged)
    budget = Budget(0.5, UNIT)
    run_pulls([_account('alpha-pm.com')], Ledger('finder-find', FIND_REASONS, FIND_FLAGS)
              .stage('linkedin'), apify=apify, config=CONFIG, budget=budget)
    check('M: one run with the budget as its ceiling, charged its own bill',
          ([pull_key_for_input(c[1], CONFIG) for c in apify.calls], [c[2] for c in apify.calls],
           round(budget.spent_usd, 6)), (['M'], [0.5], 0.07))
    budget = Budget(0.5, UNIT)
    run_pulls([_account('alpha-pm.com')], Ledger('finder-find', FIND_REASONS, FIND_FLAGS)
              .stage('linkedin'), apify=Fixture(), config=CONFIG, budget=budget)
    check('M on a fixture: one start fee', round(budget.spent_usd, 6), 0.02)


def test_ceiling_hit_is_capped() -> None:
    """A run that reaches its charge ceiling ends SUCCEEDED with fewer
    people, silently: the pull row says so (linkedin:capped)."""
    def at_ceiling(actor, input):
        people = [{'firstName': f'P{i}', 'lastName': 'X'} for i in range(120)]
        return ApifyRun(actor=actor, status='SUCCEEDED', items=people, usd=0.32, run_id='c1')
    budget = Budget(0.32, UNIT)
    led = Ledger('finder-find', FIND_REASONS, FIND_FLAGS)
    run_pulls([_account('alpha-pm.com')], led.stage('linkedin'), apify=BilledApify(at_ceiling),
              config=CONFIG, budget=budget)
    led.balance()
    flags = [(f['id'], f['reason'], f['detail']) for f in led.stage('linkedin').to_dict()['flags']]
    check('ceiling reached: capped, with why', flags,
          [('pull:alpha-pm.com:M', 'linkedin:capped',
            '120 items: the run reached its $0.32 charge ceiling')])


def test_never_created_runs_cost_nothing() -> None:
    """A start POST that failed (or a client that raised) leaves an ERROR
    run with no id: nothing was billed, so no charge site floors it."""
    def never(actor, input):
        return ApifyRun(actor=actor, status='ERROR', items=[], usd=0.0, error='POST -> 400')
    budget = Budget(0.5, UNIT)
    run_pulls([_account('alpha-pm.com')], Ledger('finder-find', FIND_REASONS, FIND_FLAGS)
              .stage('linkedin'), apify=BilledApify(never), config=CONFIG, budget=budget)

    class Raises(BilledApify):
        def run_actor(self, actor, input, *, timeout_s=None, max_charge_usd=None):
            raise ConnectionError('network down')
    run_pulls([_account('beta-pm.com')], Ledger('finder-find', FIND_REASONS, FIND_FLAGS)
              .stage('linkedin'), apify=Raises(never), config=CONFIG, budget=budget)
    check('pulls: unstarted runs and runs that raised cost $0', budget.spent_usd, 0.0)
    account = _account('acme.com')
    people = [Person(account=account, first_name='Ann', last_name='Able', email='ann@acme.com')]
    budget = Budget(0.1, UNIT)
    verify(people, Ledger('finder', REASONS, FLAGS).stage('verify'), apify=BilledApify(never),
           config=CONFIG, budget=budget, catch_all={})
    probe_catch_all(['acme.com'], apify=BilledApify(never), config=CONFIG, budget=budget)
    check('verify and the catch-all probe: $0 for runs never created', budget.spent_usd, 0.0)


def _vulnv_rows(input: dict, status: str = 'valid') -> list[dict]:
    return [{'input_email': e, 'checked': True, 'status': status, 'error': None}
            for e in input.get('emails') or []]


def test_vulnv_charge_sites() -> None:
    account = _account('acme.com')
    people = [Person(account=account, first_name='Ann', last_name='Able', email='ann@acme.com'),
              Person(account=account, first_name='Bo', last_name='Bell', email='bo@acme.com')]

    def billed(usd):
        return BilledApify(lambda actor, input: ApifyRun(
            actor=actor, status='SUCCEEDED', items=_vulnv_rows(input), usd=usd))

    budget = Budget(0.1, UNIT)
    apify = billed(0.0099)
    verify(people, Ledger('finder', REASONS, FLAGS).stage('verify'), apify=apify, config=CONFIG,
           budget=budget, catch_all={})
    check('verify charges what Apify billed', budget.by_kind, {'verify': 0.0099})
    check('verify: ceiling is the budget left', apify.calls[0][2], 0.1)
    budget = Budget(0.1, UNIT)
    verify(people, Ledger('finder', REASONS, FLAGS).stage('verify'), apify=billed(0.0),
           config=CONFIG, budget=budget, catch_all={})
    check('verify floor: 2 results x $0.002 + $0.00005 a run',
          round(budget.spent_usd, 8), round(2 * 0.002 + 0.00005, 8))

    budget = Budget(0.1, UNIT)
    budget.charge('verify', usd=0.01)
    apify = BilledApify(lambda actor, input: ApifyRun(
        actor=actor, status='SUCCEEDED', items=_vulnv_rows(input, 'invalid'), usd=0.00605))
    probe_catch_all(['acme.com'], apify=apify, config=CONFIG, budget=budget)
    check('catch-all probe charges what Apify billed',
          round(budget.by_kind['catch_all_probe'], 8), 0.00605)
    check('probe: ceiling is the budget left', round(apify.calls[0][2], 6), 0.09)
    budget = Budget(0.1, UNIT)
    probe_catch_all(['acme.com'], apify=BilledApify(lambda actor, input: ApifyRun(
        actor=actor, status='SUCCEEDED', items=_vulnv_rows(input, 'invalid'), usd=0.0)),
        config=CONFIG, budget=budget)
    check('probe floor: 3 results x $0.002 + $0.00005 a run',
          round(budget.spent_usd, 8), round(3 * 0.002 + 0.00005, 8))

    guessed = Account(**{**_account('acme.com').__dict__, 'email_convention': 'first'})
    person = Person(account=guessed, first_name='Cy', last_name='Cole')
    budget = Budget(0.1, UNIT)
    apify = billed(0.00205)
    apply_convention([person], Ledger('finder', REASONS, FLAGS).stage('convention'), apify=apify,
                     config=CONFIG, budget=budget, catch_all={})
    check('convention verify charges what Apify billed', budget.by_kind, {'verify': 0.00205})
    check('convention: one guess sent, with a ceiling',
          (apify.calls[0][1], apify.calls[0][2]), ({'emails': ['cy@acme.com']}, 0.1))


def test_presence_charge_sites() -> None:
    url1, url2 = 'https://www.linkedin.com/in/ann-able', 'https://www.linkedin.com/in/bo-bell'
    needed = [{'record_id': rid, 'linkedin': url, 'company_name': 'Acme', 'company_linkedin': '',
               'account_id': 'acct-1'} for rid, url in (('p1', url1), ('p2', url2))]
    cfg = CONFIG['presence']

    def answer(actor, input):
        if actor == cfg['profile_actor']:
            items = [{'linkedinUrl': u, 'connectionsCount': 100,
                      'currentPosition': [{'companyName': 'Acme'}], 'originalQuery': {'url': u}}
                     for u in input['urls']]
            return ApifyRun(actor=actor, status='SUCCEEDED', items=items, usd=0.0123)
        if actor == cfg['posts_actor']:   # no posts, and Apify reported nothing
            return ApifyRun(actor=actor, status='SUCCEEDED', items=[], usd=0.0)
        return ApifyRun(actor=actor, status='SUCCEEDED', usd=0.002, items=[
            {'createdAt': '2026-10-01T00:00:00Z', 'query': {'profile': url1}}])
    apify = BilledApify(answer)
    tmp = tempfile.mkdtemp()
    try:
        code, rep = presence.run_presence(needed=needed, label='t', apify=apify,
                                          today='2026-10-14', cache_dir=tmp,
                                          runs_directory=tmp, no_report=True)
    finally:
        shutil.rmtree(tmp)
    check('presence: exit 0', code, 0)
    by_kind = rep['cost']['by_kind']
    check('profile read charges what Apify billed', by_kind.get('presence_profile'), 0.0123)
    check('posts floor: 2 profiles with no post x $0.001 + $0.00005 a run',
          by_kind.get('presence_post'), round(2 * 0.001 + 0.00005, 4))
    check('comments charge what Apify billed', by_kind.get('presence_comment'), 0.002)
    check('each read started with the budget left as its ceiling',
          [round(c[2], 6) for c in apify.calls],
          [0.25, round(0.25 - 0.0123, 6), round(0.25 - 0.0123 - 0.00205, 6)])
    check('verdicts', {r['record_id']: r['verdict'] for r in rep['report']['rows']},
          {'p1': 'strong', 'p2': 'weak'})


def main() -> int:
    tests = (test_waits_for_the_bill, test_cost_from_events_when_the_total_lags, test_run_cost,
             test_ceiling, test_free_failed_and_broken_runs, test_true_prices,
             test_pulls_charge_the_run, test_ceiling_hit_is_capped, test_vulnv_charge_sites,
             test_presence_charge_sites,
             test_settle_waits_only_for_what_prices_the_run, test_never_created_runs_cost_nothing)
    for fn in tests:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - a crash is a failure, not an abort
            FAILURES.append(f'{fn.__name__} raised {type(e).__name__}: {e}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILED\n')
        for f in FAILURES:
            print(f'  - {f}\n')
        return 1
    print(f'all {len(tests)} apify cost tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
