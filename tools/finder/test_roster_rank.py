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

from ..ingest.ledger import Ledger, LedgerError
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
    """12-line stand-in for U1's Budget — never imported, so this test
    never blocks on U1."""

    def __init__(self, cap: float = 1000.0, force_exceed: bool = False):
        self.cap = cap
        self.spent = 0.0
        self.force_exceed = force_exceed
        self.charges: list[tuple[str, int, float]] = []

    def would_exceed(self, kind: str, n: int = 1) -> bool:
        return self.force_exceed or self.spent >= self.cap

    def charge(self, kind: str, n: int = 1, usd: float | None = None) -> None:
        amount = usd or 0.0
        self.spent += amount
        self.charges.append((kind, n, amount))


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
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        p1 = make_person(acct, first='Amy', last='First', title='Leasing Manager',
                          urn='ACwAA_1')
        p2 = make_person(acct, first='Bea', last='Second', title='Leasing Manager',
                          urn='ACwAA_2')
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        rank([p1, p2], stage, apify=fake, demand=None, picks_per_account=10,
             budget=StubBudget(), config=DEFAULT_CONFIG)
        self.assertIn('rank:slice_taken', stop_reasons(stage))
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
                   budget=StubBudget(), config=DEFAULT_CONFIG)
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
        # Four L4 Ops titles collide into the SAME two possible slices for
        # this account (Ops/L4/podcast, Ops/L4/mentorship — 'approach' is
        # part of the slice, so an account can hold at most one pick per
        # lane regardless of how many L4 candidates it has). A rejected
        # candidate (`rank:slice_taken`) must never spend a lane counter —
        # only the one person actually appended to `picks` may.
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct = make_account()
        titles = ['Owner', 'Founder', 'President', 'Managing Partner', 'Head of Operations']
        people = [make_person(acct, first=f'P{i}', last=f'L{i}', title=t, urn=f'ACwAA_{i}')
                  for i, t in enumerate(titles)]
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        demand = {'podcast': 2, 'mentorship': 2}
        out = rank(people, stage, apify=fake, demand=demand, picks_per_account=10,
                   budget=StubBudget(), config=DEFAULT_CONFIG)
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
        ledger = new_ledger()
        stage = ledger.stage('rank')
        acct1 = make_account(domain='acme1.com')
        acct2 = make_account(domain='acme2.com')
        titles = ['Owner', 'Founder', 'President', 'Managing Partner', 'Head of Operations']
        people = (
            [make_person(acct1, first=f'A{i}', last=f'L{i}', title=t, urn=f'ACwAA_a{i}')
             for i, t in enumerate(titles)]
            + [make_person(acct2, first=f'B{i}', last=f'L{i}', title=t, urn=f'ACwAA_b{i}')
               for i, t in enumerate(titles)]
        )
        fake = FakeApify(ApifyRun(actor='x', status='FAILED', items=[], usd=0.0))
        demand = {'podcast': 2, 'mentorship': 2}
        out = rank(people, stage, apify=fake, demand=demand, picks_per_account=10,
                   budget=StubBudget(), config=DEFAULT_CONFIG)
        by_account = [p for p in out if p.account.domain == 'acme2.com']
        # account 1 only ever needed (and only ever spent) ONE lane
        # counter for its one real pick — account 2 must still see BOTH
        # lanes available, not the all-sales fallback a fully-drained
        # demand would force it into.
        self.assertEqual(sorted(p.approach for p in by_account), ['mentorship', 'podcast'])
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


if __name__ == '__main__':
    unittest.main()
