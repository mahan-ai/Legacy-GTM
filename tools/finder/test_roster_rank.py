"""
Fixture tests for station 1 (roster) and station 2 (rank). Stdlib only, no
network: every Apify call goes through `FakeApify`, whose `run_actor`
returns an `ApifyRun` built from one of this unit's fixture files.

Run: `python3 -m tools.finder.test_roster_rank`
"""
from __future__ import annotations

import json
import os
import unittest

from ..ingest.enrich import Classification
from ..ingest.ledger import Ledger, LedgerError
from . import rank as rank_mod
from .models import Account, ApifyRun, Person
from .rank import choose_approach, rank
from .reasons import FLAGS, REASONS
from .roster import harvest

_FIXTURES = os.path.join(os.path.dirname(__file__), 'fixtures')

DEFAULT_CONFIG = {
    'apify': {
        'profile_actor': 'harvestapi~linkedin-profile-scraper',
        'profile_mode': 'Profile details no email ($4 per 1k)',
    },
    'drop_on_resolve_failure': False,
}

# The 2026-09-15 discovery caps, as `config.json` ships them.
CAPPED_CONFIG = {**DEFAULT_CONFIG, 'per_slice_candidates': 3,
                 'candidates_per_account': 12}
# One candidate per function/level bucket — the pre-2026-09-15 rank rule,
# pinned here so the tests that are about DEMAND SPENDING (which needs a
# rejected candidate) keep testing exactly that and nothing else.
ONE_PER_SLICE = {**DEFAULT_CONFIG, 'per_slice_candidates': 1}


def load_run(fixture_name: str, actor: str = 'test-actor') -> ApifyRun:
    with open(os.path.join(_FIXTURES, fixture_name)) as f:
        data = json.load(f)
    return ApifyRun(actor=actor, status=data['status'], items=data.get('items', []),
                     usd=data.get('usd', 0.0), error=data.get('error'))


class FakeApify:
    """Returns the same canned `ApifyRun` for every call and records what
    it was asked to run — enough for a station that calls `run_actor` once
    per account (roster) or once per whole batch (rank)."""

    def __init__(self, run: ApifyRun):
        self.run = run
        self.calls: list[tuple[str, dict]] = []

    def run_actor(self, actor, input, *, timeout_s=None):
        self.calls.append((actor, input))
        return self.run


class StubBudget:
    """Small stand-in for U1's Budget — never imported, so this test never
    blocks on U1. `unit_cost` is only consulted for a `charge()` with no
    explicit `usd` (the model tail is billed that way: a per-title
    estimate, not a receipt from the vendor)."""

    def __init__(self, cap: float = 1000.0, force_exceed: bool = False,
                 unit_cost: dict[str, float] | None = None):
        self.cap = cap
        self.spent = 0.0
        self.force_exceed = force_exceed
        self.unit_cost = dict(unit_cost or {})
        self.charges: list[tuple[str, int, float]] = []

    @property
    def spent_usd(self) -> float:
        return self.spent

    def would_exceed(self, kind: str, n: int = 1) -> bool:
        return self.force_exceed or self.spent >= self.cap

    def charge(self, kind: str, n: int = 1, usd: float | None = None) -> None:
        amount = usd if usd is not None else self.unit_cost.get(kind, 0.0) * n
        self.spent += amount
        self.charges.append((kind, n, amount))


class FakeClassifier:
    """The injected stand-in for `tools/ingest/llm.py`'s `classify_titles`.
    Records what it was asked, answers only from `answers`, so a test can
    prove both what reached the model and what never did."""

    def __init__(self, answers: dict[str, Classification] | None = None,
                 raises: Exception | None = None):
        self.answers = answers or {}
        self.raises = raises
        self.calls: list[list[str]] = []

    def __call__(self, titles: list[str]) -> dict[str, Classification]:
        self.calls.append(list(titles))
        if self.raises is not None:
            raise self.raises
        return {t: self.answers[t] for t in titles if t in self.answers}


def make_account(domain='acme.com', **kw) -> Account:
    defaults = dict(
        record_id=f'rec-{domain}', name='Acme Realty', domain=domain,
        linkedin='https://www.linkedin.com/company/acme',
        employee_range='11-50', sub_niche=['Third-party PM'],
        sweep_state=None, catch_all=None, email_convention=None,
    )
    defaults.update(kw)
    return Account(**defaults)


def make_person(account, first='Jane', last='Doe', title='Property Manager',
                 urn='ACwAA_TEST', roster_company='Acme Realty', **kw) -> Person:
    return Person(account=account, first_name=first, last_name=last, job_title=title,
                  urn=urn, roster_company=roster_company, **kw)


def new_ledger() -> Ledger:
    return Ledger('finder_test', vocabulary=REASONS, flag_vocabulary=FLAGS)


def stop_reasons(stage) -> list[str]:
    return [s.reason for s in stage._stopped]


def flag_reasons(stage) -> list[str]:
    return [s.reason for s in stage._flags]


# --------------------------------------------------------------- roster tests

class RosterTests(unittest.TestCase):
    def test_account_not_available_stops_before_any_apify_call(self):
        ledger = new_ledger()
        stage = ledger.stage('roster')
        acct = make_account(sweep_state='Engaged')
        fake = FakeApify(load_run('apify_roster_empty.json'))
        harvest([acct], stage, apify=fake, budget=StubBudget())
        self.assertEqual(stop_reasons(stage), ['roster:account_not_available'])
        self.assertEqual(stage._stopped[0].detail, 'Engaged')
        self.assertEqual(fake.calls, [])
        stage.balance()

    def test_no_domain_stops(self):
        ledger = new_ledger()
        stage = ledger.stage('roster')
        acct = make_account(domain='')
        fake = FakeApify(load_run('apify_roster_empty.json'))
        harvest([acct], stage, apify=fake, budget=StubBudget())
        self.assertEqual(stop_reasons(stage), ['roster:no_domain'])
        self.assertEqual(fake.calls, [])
        stage.balance()

    def test_no_company_linkedin_stops(self):
        ledger = new_ledger()
        stage = ledger.stage('roster')
        acct = make_account(linkedin=None)
        fake = FakeApify(load_run('apify_roster_empty.json'))
        harvest([acct], stage, apify=fake, budget=StubBudget())
        self.assertEqual(stop_reasons(stage), ['roster:no_company_linkedin'])
        self.assertEqual(fake.calls, [])
        stage.balance()

    def test_budget_exceeded_stops_before_apify_call(self):
        ledger = new_ledger()
        stage = ledger.stage('roster')
        acct = make_account()
        fake = FakeApify(load_run('apify_roster_empty.json'))
        harvest([acct], stage, apify=fake, budget=StubBudget(force_exceed=True))
        self.assertEqual(stop_reasons(stage), ['roster:budget_exceeded'])
        self.assertEqual(fake.calls, [])
        stage.balance()

    def test_actor_failed_stops_and_still_charges_budget(self):
        ledger = new_ledger()
        stage = ledger.stage('roster')
        acct = make_account()
        fake = FakeApify(load_run('apify_roster_failed.json'))
        budget = StubBudget()
        harvest([acct], stage, apify=fake, budget=budget)
        self.assertEqual(stop_reasons(stage), ['roster:actor_failed'])
        self.assertTrue(stage._stopped[0].detail.startswith('FAILED:'))
        # charged even though the run failed (n=0 since items=[])
        self.assertEqual(budget.charges, [('roster_profile', 0, 0.0004)])
        stage.balance()

    def test_empty_run_stops(self):
        ledger = new_ledger()
        stage = ledger.stage('roster')
        acct = make_account()
        fake = FakeApify(load_run('apify_roster_empty.json'))
        harvest([acct], stage, apify=fake, budget=StubBudget())
        self.assertEqual(stop_reasons(stage), ['roster:empty'])
        stage.balance()

    def test_success_dedupes_by_urn_and_flags_duplicate(self):
        ledger = new_ledger()
        stage = ledger.stage('roster')
        acct = make_account()
        fake = FakeApify(load_run('apify_roster_success.json'))
        people = harvest([acct], stage, apify=fake, cap=50, budget=StubBudget())
        # 6 raw items, one exact duplicate URN -> 5 unique people out
        self.assertEqual(len(people), 5)
        urns = [p.urn for p in people if p.urn]
        self.assertEqual(len(urns), len(set(urns)))
        self.assertEqual(flag_reasons(stage), ['roster:duplicate_profile'])
        self.assertEqual(stage._flags[0].detail, '1 dropped')
        self.assertEqual(stage._passed, {acct.ledger_id: None})
        stage.balance()
        # a fallback title/company (no currentPositions) still resolved
        sam = next(p for p in people if p.first_name == 'Sam')
        self.assertEqual(sam.job_title, 'Barista')
        self.assertEqual(sam.roster_company, 'Acme Realty')
        # a currentPositions[0] title resolved over any flat fallback
        jane = next(p for p in people if p.first_name == 'Jane')
        self.assertEqual(jane.job_title, 'Property Manager')

    def test_success_flags_capped_when_items_hit_the_cap(self):
        ledger = new_ledger()
        stage = ledger.stage('roster')
        acct = make_account()
        fake = FakeApify(load_run('apify_roster_success.json'))
        # 6 raw items in the fixture; cap=6 means "the actor may have more"
        harvest([acct], stage, apify=fake, cap=6, budget=StubBudget())
        self.assertIn('roster:capped', flag_reasons(stage))
        self.assertIn('roster:duplicate_profile', flag_reasons(stage))
        stage.balance()

    def test_dropped_duplicate_never_reaches_rank(self):
        """The deduped roster output must arrive into a fresh rank stage
        with no LedgerError — a duplicate URN raises there, so the dedupe
        in harvest() has to have already removed it."""
        ledger = new_ledger()
        roster_stage = ledger.stage('roster')
        acct = make_account()
        fake = FakeApify(load_run('apify_roster_success.json'))
        people = harvest([acct], roster_stage, apify=fake, cap=50, budget=StubBudget())
        rank_stage = ledger.stage('rank')
        rank_stage.arrive(people)  # would raise LedgerError on a duplicate id


# ----------------------------------------------------------------- rank tests

class RankTests(unittest.TestCase):
    def test_no_name_stops(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        p = make_person(acct, first='', last='Smith', title='Property Manager')
        rank([p], stage, apify=FakeApify(load_run('apify_roster_empty.json')),
             demand=None, picks_per_account=10, budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertEqual(stop_reasons(stage), ['rank:no_name'])
        stage.balance()

    def test_unclassified_title_stops(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        p = make_person(acct, title='Barista')
        self.assertIsNone(p.target_level)  # sanity: not classified before rank runs it
        rank([p], stage, apify=FakeApify(load_run('apify_roster_empty.json')),
             demand=None, picks_per_account=10, budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertEqual(stop_reasons(stage), ['rank:unclassified_title'])
        stage.balance()

    def test_unmapped_function_stops(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        # classifies to L3 / Finance — a real target level, no function slot
        p = make_person(acct, title='Controller')
        rank([p], stage, apify=FakeApify(load_run('apify_roster_empty.json')),
             demand=None, picks_per_account=10, budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertEqual(stop_reasons(stage), ['rank:unmapped_function'])
        self.assertEqual(p.target_level, 'L3')
        self.assertEqual(p.role_type, 'Finance')
        stage.balance()

    def test_slice_taken_without_budget_gate(self):
        # Four people in ONE function/level bucket, the shipped cap of 3:
        # three are kept as candidates, the fourth is the only one cut.
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        people = [make_person(acct, first=f'P{i}', last=f'L{i}', title='Leasing Manager',
                               urn=f'ACwAA_{i}') for i in range(4)]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank(people, stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(), config=CAPPED_CONFIG)
        self.assertEqual(len(out), 3)
        self.assertEqual(stop_reasons(stage), ['rank:slice_taken'])
        self.assertEqual(stage._stopped[0].detail, 'Leasing/L2: 3 candidates already kept')
        stage.balance()

    def test_over_account_cap_stops(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        p1 = make_person(acct, first='Amy', last='First', title='Leasing Manager',
                          urn='ACwAA_1')
        p2 = make_person(acct, first='Ben', last='Maint', title='Maintenance Manager',
                          urn='ACwAA_2')
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        rank([p1, p2], stage, apify=fake, demand=None, picks_per_account=1,
             budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertIn('rank:over_account_cap', stop_reasons(stage))
        stage.balance()

    def test_resolve_budget_exceeded_stops_the_remainder_no_apify_call(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        p = make_person(acct, title='Leasing Manager', urn='ACwAA_1')
        fake = FakeApify(load_run('apify_roster_empty.json'))
        out = rank([p], stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(force_exceed=True), config=DEFAULT_CONFIG)
        self.assertEqual(stop_reasons(stage), ['rank:budget_exceeded'])
        self.assertEqual(out, [])
        self.assertEqual(fake.calls, [])  # resolve never called once the gate trips
        stage.balance()

    def test_resolve_join_across_two_accounts_uses_per_account_windows(self):
        """One rank() call, two accounts, four picks — exercises the real
        shape of the resolve step: one Apify call for everyone, joined back
        per-account by name. Covers all four resolve outcomes at once:
        a successful join (jane, mike), the ACwAA/ACoAA id-mismatch trap
        (jane: the input urn and the resolved `id` are deliberately
        different strings, per e6_urn_resolve.json), a leaver caught by the
        company check (bob), and a name that never joins (alice)."""
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct1 = make_account(domain='acme.com', name='Acme Realty')
        acct2 = make_account(domain='beta.com', name='Beta Property Group')
        # the input urn is an ACwAA-style id; the fixture's matching item
        # comes back with a completely different ACoAA-style `id` — the
        # join must go by name, never by echoing this urn.
        jane = make_person(acct1, first='Jane', last='Doe', title='Property Manager',
                            urn='ACwAABYW-ekBTa0oa8AKN_NxNMmQCDZSKtgDwsU',
                            roster_company='Acme Realty')
        bob = make_person(acct1, first='Bob', last='Smith', title='Leasing Manager',
                           urn='ACwAA_BOB_URN', roster_company='Acme Realty')
        alice = make_person(acct2, first='Alice', last='Jones', title='Leasing Manager',
                             urn='ACwAA_ALICE', roster_company='Beta Property Group')
        mike = make_person(acct2, first='Mike', last='Lee', title='Maintenance Manager',
                            urn='ACwAA_MIKE', roster_company='Beta Property Group')
        fake = FakeApify(load_run('apify_profile_resolve.json'))
        out = rank([jane, bob, alice, mike], stage, apify=fake, demand=None,
                   picks_per_account=10, budget=StubBudget(), config=DEFAULT_CONFIG)

        self.assertEqual(len(out), 3)  # Person has no __hash__, compare as a list
        self.assertIn(jane, out)
        self.assertIn(alice, out)
        self.assertIn(mike, out)
        self.assertNotIn(bob, out)
        self.assertEqual(jane.linkedin, 'https://www.linkedin.com/in/jane-doe-abc123')
        self.assertEqual(mike.linkedin, 'https://www.linkedin.com/in/mike-lee-ghi789')
        self.assertIsNone(alice.linkedin)
        self.assertEqual(stop_reasons(stage), ['rank:left_company'])
        self.assertEqual(stage._stopped[0].id, bob.ledger_id)
        self.assertEqual(flag_reasons(stage), ['rank:slug_unresolved'])
        self.assertEqual(stage._flags[0].id, alice.ledger_id)
        stage.balance()

    def test_resolve_builds_linkedin_from_public_identifier_when_url_missing(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        p = make_person(acct, first='Nia', last='Slug', title='Leasing Manager',
                         urn='ACwAA_NIA', roster_company='Acme Realty')
        run = ApifyRun(actor='x', status='SUCCEEDED', usd=0.004, items=[
            {'firstName': 'Nia', 'lastName': 'Slug', 'publicIdentifier': 'nia-slug-1',
             'currentPosition': [{'companyName': 'Acme Realty'}]},
        ])
        out = rank([p], stage, apify=FakeApify(run), demand=None, picks_per_account=10,
                   budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertEqual(out, [p])
        self.assertEqual(p.linkedin, 'https://www.linkedin.com/in/nia-slug-1')
        stage.balance()

    def test_resolve_failed_flags_and_passes_by_default(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        p = make_person(acct, title='Leasing Manager', urn='ACwAA_1')
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.001,
                                   error='actor crashed'))
        out = rank([p], stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertEqual(out, [p])
        self.assertIsNone(p.linkedin)
        self.assertEqual(flag_reasons(stage), ['rank:resolve_failed'])
        self.assertEqual(stop_reasons(stage), [])
        stage.balance()

    def test_resolve_failed_stops_when_drop_on_resolve_failure_configured(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        p = make_person(acct, title='Leasing Manager', urn='ACwAA_1')
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.001))
        cfg = {**DEFAULT_CONFIG, 'drop_on_resolve_failure': True}
        out = rank([p], stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(), config=cfg)
        self.assertEqual(out, [])
        self.assertEqual(stop_reasons(stage), ['rank:resolve_failed'])
        self.assertEqual(flag_reasons(stage), ['rank:resolve_failed'])
        stage.balance()

    def test_picks_never_exceed_picks_per_account(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        titles = ['Owner', 'Director of Leasing', 'Regional Manager', 'Leasing Manager',
                   'Maintenance Manager']
        people = [make_person(acct, first=f'P{i}', last=f'L{i}', title=t, urn=f'ACwAA_{i}')
                  for i, t in enumerate(titles)]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank(people, stage, apify=fake, demand=None, picks_per_account=2,
                   budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertLessEqual(len(out), 2)
        stage.balance()

    def test_no_two_picks_at_one_account_share_a_slice(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        titles = ['Owner', 'Director of Leasing', 'Regional Manager', 'Leasing Manager',
                   'Maintenance Manager']
        people = [make_person(acct, first=f'P{i}', last=f'L{i}', title=t, urn=f'ACwAA_{i}')
                  for i, t in enumerate(titles)]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank(people, stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(), config=DEFAULT_CONFIG)
        slices = [p.slice for p in out]
        self.assertEqual(len(slices), len(set(slices)))
        stage.balance()

    def test_no_demand_never_asserts_an_approach(self):
        # The 2026-09-15 defect: a run with no `--demand` file stamped
        # `.../sales` on every L1-L4 person (a default masquerading as a
        # decision), and ingest wrote it to Attio verbatim. Without demand
        # the approach is UNKNOWN — the slice stays two tokens and
        # `person.approach` stays unset, for every level, L4 included.
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        titles = ['Owner', 'Director of Leasing', 'Regional Manager', 'Leasing Manager',
                   'Maintenance Manager']
        people = [make_person(acct, first=f'P{i}', last=f'L{i}', title=t, urn=f'ACwAA_{i}')
                  for i, t in enumerate(titles)]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank(people, stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertTrue(out)
        for person in out:
            self.assertIsNone(person.approach)
            self.assertEqual(person.slice, f'{person.function}/{person.target_level}')
            self.assertNotIn('sales', person.slice)
            self.assertNotIn('podcast', person.slice)
            self.assertNotIn('mentorship', person.slice)
        stage.balance()

    def test_demand_given_still_asserts_an_approach(self):
        # The companion case: a demand file present keeps today's behaviour
        # exactly — L1-L3 sales, L4 spends the lane counters — so this fix
        # only changes the no-demand path.
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        titles = ['Director of Leasing', 'Regional Manager', 'Leasing Manager']
        people = [make_person(acct, first=f'P{i}', last=f'L{i}', title=t, urn=f'ACwAA_{i}')
                  for i, t in enumerate(titles)]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        demand = {'sales': 10}
        out = rank(people, stage, apify=fake, demand=demand, picks_per_account=10,
                   budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertTrue(out)
        for person in out:
            self.assertEqual(person.approach, 'sales')
            self.assertEqual(person.slice, f'{person.function}/{person.target_level}/sales')
        stage.balance()

    def test_no_demand_two_l4s_at_one_account_collide(self):
        # Before the fix, two L4s at one account got DIFFERENT slices
        # without demand (podcast/mentorship alternation) and both
        # survived. Without a decided lane there is only one L4 slot per
        # account to give away — the second must collide, same as any
        # other same-function/level pair.
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        people = [make_person(acct, first='A', last='One', title='Owner', urn='ACwAA_a'),
                  make_person(acct, first='B', last='Two', title='Founder', urn='ACwAA_b')]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank(people, stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(), config=ONE_PER_SLICE)
        self.assertEqual(len(out), 1)
        self.assertEqual(stop_reasons(stage).count('rank:slice_taken'), 1)
        stage.balance()

    def test_l4_alternation_is_50_50_over_six_l4s(self):
        results = [choose_approach('L4', i, None) for i in range(6)]
        self.assertEqual(results.count('podcast'), 3)
        self.assertEqual(results.count('mentorship'), 3)
        self.assertEqual(results, ['podcast', 'mentorship'] * 3)

    def test_choose_approach_defaults_to_sales_for_l1_l3_with_no_demand(self):
        for level in ('L1', 'L2', 'L3'):
            self.assertEqual(choose_approach(level, 0, None), 'sales')

    def test_choose_approach_spends_demand_then_falls_back(self):
        demand = {'podcast': 1, 'mentorship': 0}
        self.assertEqual(choose_approach('L4', 0, demand), 'podcast')
        self.assertEqual(demand['podcast'], 0)
        # podcast counter now exhausted, mentorship was already 0 ->
        # falls back to the default alternation rule
        self.assertEqual(choose_approach('L4', 1, demand), 'mentorship')

    def test_demand_only_spent_for_people_actually_kept(self):
        # Five L4 Ops titles, one candidate per bucket (`ONE_PER_SLICE`):
        # four of them are rejected `rank:slice_taken`, and a rejected
        # candidate must never spend a lane counter — only the one person
        # actually appended to `picks` may. Pinned at one per slice on
        # purpose: this test is about the SPENDING rule, and it needs
        # rejects to exist at all.
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        titles = ['Owner', 'Founder', 'President', 'Managing Partner', 'Head of Operations']
        people = [make_person(acct, first=f'P{i}', last=f'L{i}', title=t, urn=f'ACwAA_{i}')
                  for i, t in enumerate(titles)]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        demand = {'podcast': 2, 'mentorship': 2}
        out = rank(people, stage, apify=fake, demand=demand, picks_per_account=10,
                   budget=StubBudget(), config=ONE_PER_SLICE)
        self.assertEqual([(p.first_name, p.slice) for p in out], [('P0', 'Ops/L4/podcast')])
        self.assertEqual(stop_reasons(stage).count('rank:slice_taken'), 4)
        # the caller's own `demand` dict is never mutated (rank() copies
        # it) — the fix is verified below via the cross-account carry-over,
        # which only holds if the copy inside rank() wasn't over-spent.
        self.assertEqual(demand, {'podcast': 2, 'mentorship': 2})
        stage.balance()

    def test_demand_carries_over_to_the_next_account_not_drained_by_rejects(self):
        # Regression for the exact leak: account 1's rejected L4 candidates
        # must not silently drain the lane demand a LATER account in the
        # same batch still needs.
        #
        # Two podcast slots, no mentorship demand, one candidate per bucket
        # (so rejects exist), three L4 Ops titles at each of two accounts.
        # Kept: A0 (spends podcast 2 -> 1) and B0. B0 must be 'podcast' —
        # the second real slot. If account 1's two REJECTS had also spent,
        # podcast would be 0 by account 2 and the default alternation would
        # hand B0 'mentorship' instead, which is precisely the bug.
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct1 = make_account(domain='acme1.com')
        acct2 = make_account(domain='acme2.com')
        titles = ['Owner', 'Founder', 'President']
        people = (
            [make_person(acct1, first=f'A{i}', last=f'L{i}', title=t, urn=f'ACwAA_a{i}')
             for i, t in enumerate(titles)]
            + [make_person(acct2, first=f'B{i}', last=f'L{i}', title=t, urn=f'ACwAA_b{i}')
               for i, t in enumerate(titles)]
        )
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        demand = {'podcast': 2, 'mentorship': 0}
        out = rank(people, stage, apify=fake, demand=demand, picks_per_account=10,
                   budget=StubBudget(), config=ONE_PER_SLICE)
        by_account = [p for p in out if p.account.domain == 'acme2.com']
        self.assertEqual([p.approach for p in by_account], ['podcast'])
        self.assertEqual(stop_reasons(stage).count('rank:slice_taken'), 4)
        stage.balance()

    def test_arrive_covers_the_whole_roster_not_just_the_picks(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        people = [make_person(acct, first='A', last='One', title='Barista', urn='u1'),
                  make_person(acct, first='B', last='Two', title='Leasing Manager', urn='u2')]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        rank(people, stage, apify=fake, demand=None, picks_per_account=10,
             budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertEqual(len(stage._arrived), 2)
        stage.balance()


# ------------------------------------------------- candidate-cap tests (2026-09-15)

class CandidateCapTests(unittest.TestCase):
    """Rank keeps a BENCH now, not one person per slice: up to
    `per_slice_candidates` per function/level and `candidates_per_account`
    per account. The distinct-slice rule still exists — it lives at
    dispatch/fill, where the lane is known. See rank.py's docstring."""

    def test_three_candidates_per_bucket_reach_the_waterfall(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        people = [make_person(acct, first=f'P{i}', last=f'L{i}', title='Regional Manager',
                               urn=f'ACwAA_{i}') for i in range(3)]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank(people, stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(), config=CAPPED_CONFIG)
        self.assertEqual(len(out), 3)
        self.assertEqual([p.slice for p in out], ['Ops/L2'] * 3)
        self.assertEqual(stop_reasons(stage), [])
        stage.balance()

    def test_candidates_per_account_caps_the_bench_at_twelve(self):
        # Five buckets x 3 candidates = 15 eligible; the account cap of 12
        # cuts the last bucket (Maintenance/L2 — lowest function rank at
        # the lowest level present).
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        titles = (['Owner', 'Founder', 'President']                       # Ops/L4
                   + ['Director of Leasing'] * 3                            # Leasing/L3
                   + ['Regional Manager'] * 3                               # Ops/L2
                   + ['Leasing Manager'] * 3                                # Leasing/L2
                   + ['Maintenance Manager'] * 3)                           # Maintenance/L2
        people = [make_person(acct, first=f'P{i}', last=f'L{i}', title=t, urn=f'ACwAA_{i}')
                  for i, t in enumerate(titles)]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank(people, stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(), config=CAPPED_CONFIG)
        self.assertEqual(len(out), 12)
        self.assertEqual(stop_reasons(stage), ['rank:over_account_cap'] * 3)
        self.assertEqual(stage._stopped[0].detail, '12 candidates already kept')
        self.assertEqual({p.slice for p in out},
                         {'Ops/L4', 'Leasing/L3', 'Ops/L2', 'Leasing/L2'})
        stage.balance()

    def test_account_cap_falls_back_to_picks_per_account_when_unconfigured(self):
        # An old call site that only knows `picks_per_account` keeps its
        # own cap — `candidates_per_account` is a config key, not a
        # silent override of the argument.
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        people = [make_person(acct, first=f'P{i}', last=f'L{i}', title='Regional Manager',
                               urn=f'ACwAA_{i}') for i in range(3)]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank(people, stage, apify=fake, demand=None, picks_per_account=2,
                   budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertEqual(len(out), 2)
        self.assertEqual(stop_reasons(stage), ['rank:over_account_cap'])
        self.assertEqual(stage._stopped[0].detail, '2 candidates already kept')
        stage.balance()

    def test_bench_is_ordered_by_level_then_title_confidence(self):
        # Same bucket (Ops/L4), the model-classified person listed FIRST in
        # roster order. A regex answer is a rule someone wrote down; a
        # model answer is a guess — so the guess never outranks it.
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        guessed = make_person(acct, first='Gil', last='Guess', title='Chief Vibes Wrangler',
                               urn='ACwAA_model')
        known = make_person(acct, first='Ada', last='Known', title='Owner', urn='ACwAA_regex')
        classifier = FakeClassifier({'Chief Vibes Wrangler': Classification(
            seniority='Owner/Founder', role_type='Executive / Owner')})
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank([guessed, known], stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(), config=CAPPED_CONFIG, classifier=classifier)
        self.assertEqual([p.first_name for p in out], ['Ada', 'Gil'])
        self.assertEqual(known.title_source, 'regex')
        self.assertEqual(guessed.title_source, 'model')
        self.assertEqual([p.target_level for p in out], ['L4', 'L4'])
        stage.balance()

    def test_l4_still_outranks_a_regex_classified_l1(self):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        low = make_person(acct, first='Ivy', last='Ic', title='Leasing Coordinator',
                           urn='ACwAA_low')
        high = make_person(acct, first='Oli', last='Owner', title='Owner', urn='ACwAA_high')
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank([low, high], stage, apify=fake, demand=None, picks_per_account=10,
                   budget=StubBudget(), config=CAPPED_CONFIG)
        self.assertEqual([p.target_level for p in out], ['L4', 'L1'])
        stage.balance()


# --------------------------------------------- model-tail tests (2026-09-15)

class ModelTailTests(unittest.TestCase):
    """The tail is `tools/ingest/llm.py`'s classifier, imported, run only on
    titles the lookup tables could not answer, and never allowed to crash a
    run or spend silently."""

    def _run(self, people, *, classifier=None, use_llm=True, budget=None,
             config=None, stats=None):
        ledger = new_ledger()
        stage = ledger.stage('rank')
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        out = rank(people, stage, apify=fake, demand=None, picks_per_account=10,
                   budget=budget or StubBudget(), config=config or CAPPED_CONFIG,
                   classifier=classifier, use_llm=use_llm, llm_stats=stats)
        stage.balance()
        return out, stage

    def test_unclassified_title_is_rescued_by_the_model(self):
        # 'Vibe Curator' misses every lookup table — no band, no role —
        # so before the tail existed this was a flat `rank:unclassified_title`.
        acct = make_account()
        p = make_person(acct, title='Vibe Curator', urn='ACwAA_1')
        classifier = FakeClassifier({'Vibe Curator': Classification(
            seniority='IC', role_type='Leasing')})
        stats: dict = {}
        out, stage = self._run([p], classifier=classifier, stats=stats)
        self.assertEqual(out, [p])
        self.assertEqual(p.target_level, 'L1')
        self.assertEqual(p.role_type, 'Leasing')
        self.assertEqual(p.function, 'Leasing')
        self.assertEqual(p.title_source, 'model')
        self.assertEqual(stop_reasons(stage), [])
        self.assertEqual(stats['people_filled'], 1)
        self.assertEqual(stats['titles_sent'], 1)
        self.assertIsNone(stats['skipped'])

    def test_model_answer_with_no_routable_function_still_stops(self):
        # 'Growth Hacker Ninja': the regex tables DO give it a role
        # (Sales & BD) and no band, so only the band is the model's to
        # fill. It fills it — and the row still stops, because a model
        # answer is not automatically a keeper: Sales & BD has no lane.
        # (This is the fixture roster's fifth person, and the live
        # 2026-09-15 reply for the title.)
        acct = make_account()
        p = make_person(acct, title='Growth Hacker Ninja', urn='ACwAA_1')
        classifier = FakeClassifier({'Growth Hacker Ninja': Classification(
            seniority='IC', role_type='Sales & BD')})
        out, stage = self._run([p], classifier=classifier)
        self.assertEqual(out, [])
        self.assertEqual(stop_reasons(stage), ['rank:unmapped_function'])
        self.assertEqual(p.target_level, 'L1')

    def test_model_that_cannot_classify_leaves_the_existing_stop(self):
        acct = make_account()
        p = make_person(acct, title='Growth Hacker Ninja', urn='ACwAA_1')
        classifier = FakeClassifier({})
        stats: dict = {}
        out, stage = self._run([p], classifier=classifier, stats=stats)
        self.assertEqual(out, [])
        self.assertEqual(stop_reasons(stage), ['rank:unclassified_title'])
        self.assertEqual(classifier.calls, [['Growth Hacker Ninja']])
        self.assertEqual(stats['skipped'], 'no_answers')

    def test_the_model_never_sees_a_title_the_regex_answered(self):
        acct = make_account()
        clean = make_person(acct, first='Pat', last='Pm', title='Property Manager',
                             urn='ACwAA_1')
        # Classified by the regex into a function we don't route — the
        # tables DID answer it, so it is not the model's business.
        unrouted = make_person(acct, first='Cy', last='Cfo', title='Controller',
                                urn='ACwAA_2')
        odd = make_person(acct, first='Gil', last='Hack', title='Growth Hacker Ninja',
                           urn='ACwAA_3')
        classifier = FakeClassifier({})
        self._run([clean, unrouted, odd], classifier=classifier)
        self.assertEqual(classifier.calls, [['Growth Hacker Ninja']])

    def test_the_model_never_overwrites_a_regex_answer(self):
        # 'Senior Manager' levels L2 off the taxonomy but has no role rule.
        # The model fills the FUNCTION only; the level it also offers (IC
        # -> L1) must not touch the band the tables already decided.
        acct = make_account()
        p = make_person(acct, title='Senior Manager', urn='ACwAA_1')
        classifier = FakeClassifier({'Senior Manager': Classification(
            seniority='IC', role_type='Leasing')})
        out, _stage = self._run([p], classifier=classifier)
        self.assertEqual(out, [p])
        self.assertEqual(p.target_level, 'L2')
        self.assertEqual(p.function, 'Leasing')

    def test_only_distinct_titles_are_sent(self):
        acct = make_account()
        people = [make_person(acct, first=f'P{i}', last=f'L{i}',
                               title='Growth Hacker Ninja' if i < 2 else 'Vibe Curator',
                               urn=f'ACwAA_{i}') for i in range(3)]
        classifier = FakeClassifier({})
        stats: dict = {}
        self._run(people, classifier=classifier, stats=stats)
        self.assertEqual(classifier.calls, [['Growth Hacker Ninja', 'Vibe Curator']])
        self.assertEqual(stats['people_pending'], 3)
        self.assertEqual(stats['titles_pending'], 2)

    def test_no_llm_restores_todays_behaviour(self):
        # `--no-llm`: the model is never called and the row keeps the exact
        # stop the pre-2026-09-15 rank gave it.
        acct = make_account()
        p = make_person(acct, title='Growth Hacker Ninja', urn='ACwAA_1')
        classifier = FakeClassifier({'Growth Hacker Ninja': Classification(
            seniority='IC', role_type='Leasing')})
        stats: dict = {}
        out, stage = self._run([p], classifier=classifier, use_llm=False, stats=stats)
        self.assertEqual(out, [])
        self.assertEqual(stop_reasons(stage), ['rank:unclassified_title'])
        self.assertEqual(classifier.calls, [])
        self.assertEqual(stats['skipped'], 'disabled: --no-llm')
        self.assertIsNone(p.title_source)

    def test_a_missing_api_key_stops_the_rows_and_says_so(self):
        acct = make_account()
        p = make_person(acct, title='Growth Hacker Ninja', urn='ACwAA_1')
        real_available = rank_mod.ingest_llm.available
        rank_mod.ingest_llm.available = lambda: False
        try:
            stats: dict = {}
            out, stage = self._run([p], classifier=None, stats=stats)
        finally:
            rank_mod.ingest_llm.available = real_available
        self.assertEqual(out, [])
        self.assertEqual(stop_reasons(stage), ['rank:unclassified_title'])
        self.assertTrue(stats['skipped'].startswith('no_api_key'), stats['skipped'])
        self.assertEqual(stats['titles_sent'], 0)

    def test_a_raising_classifier_never_crashes_the_run(self):
        acct = make_account()
        p = make_person(acct, title='Growth Hacker Ninja', urn='ACwAA_1')
        classifier = FakeClassifier(raises=RuntimeError('429 upstream'))
        stats: dict = {}
        out, stage = self._run([p], classifier=classifier, stats=stats)
        self.assertEqual(out, [])
        self.assertEqual(stop_reasons(stage), ['rank:unclassified_title'])
        self.assertTrue(stats['skipped'].startswith('error: RuntimeError'), stats['skipped'])

    def test_the_tail_is_metered_on_the_budget_per_distinct_title(self):
        acct = make_account()
        people = [make_person(acct, first=f'P{i}', last=f'L{i}',
                               title='Growth Hacker Ninja' if i < 2 else 'Vibe Curator',
                               urn=f'ACwAA_{i}') for i in range(3)]
        classifier = FakeClassifier({'Vibe Curator': Classification(
            seniority='Manager', role_type='Operations')})
        budget = StubBudget(unit_cost={'llm_classify': 0.000025})
        stats: dict = {}
        self._run(people, classifier=classifier, budget=budget, stats=stats)
        self.assertIn(('llm_classify', 2, 0.00005), budget.charges)
        self.assertEqual(stats['usd'], 0.00005)

    def test_the_budget_gate_skips_the_model_before_it_spends(self):
        acct = make_account()
        p = make_person(acct, title='Growth Hacker Ninja', urn='ACwAA_1')
        classifier = FakeClassifier({'Growth Hacker Ninja': Classification(
            seniority='IC', role_type='Leasing')})
        stats: dict = {}
        out, stage = self._run([p], classifier=classifier,
                                budget=StubBudget(force_exceed=True), stats=stats)
        self.assertEqual(out, [])
        self.assertEqual(classifier.calls, [])
        self.assertEqual(stats['skipped'], 'budget_exceeded')
        self.assertEqual(stop_reasons(stage), ['rank:unclassified_title'])


if __name__ == '__main__':
    unittest.main()
