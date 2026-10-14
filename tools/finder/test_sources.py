"""
Tests for the find path's sources (unit U1, WP-A 2026-10-05): the shapes in
`models.py`, the find vocabulary in `reasons.py`, the persona-pull config,
`http.urllib_get`, `model.py`, `pulls.py` and `teampage.py`. Stdlib only,
no network:

    python3 -m tools.finder.test_sources

Same FAILURES-list style as `test_finder.py`.
"""
from __future__ import annotations

import copy
import json
import os
import sys
import threading
import urllib.error
import urllib.request


def _no_network(*args, **kwargs):
    raise AssertionError('network call in test')


urllib.request.urlopen = _no_network  # every test below must stay off the network

from ..ingest.ledger import Ledger  # noqa: E402
from . import http as http_mod  # noqa: E402
from .budget import Budget  # noqa: E402
from .config import load as load_config  # noqa: E402
from .http import Page, Response  # noqa: E402
from .model import (FixtureModel, ModelError, OpenRouterModel, parse_json_object,  # noqa: E402
                    parse_jsonl)
from .models import (Account, ApifyRun, FoundPerson, SourceRecord, linkedin_profile_url,  # noqa: E402
                     name_key, split_full_name)
from .pulls import (LEGACY_KEYS, active_keys, parse_item, pull_input,  # noqa: E402
                    pull_key_for_input, run_pulls)
from .reasons import (FIND_FLAGS, FIND_REASONS, FIND_STAGES, FINDER_STAGES, FLAGS,  # noqa: E402
                      REASONS)
from .teampage import (EXTRACT_SYSTEM, build_extract_message, gather_pages,  # noqa: E402
                       html_to_text, page_has_people, read_team_pages, validate_rows)

FAILURES: list[str] = []
_HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = load_config()
# The rollback (`persona_pulls.active` = the five pulls of 2026-10-12): the
# tests written for the five pulls run on it, unchanged, and prove the
# rollback reproduces the finder as it was before the merged search.
LEGACY = copy.deepcopy(CONFIG)
LEGACY['persona_pulls']['active'] = list(LEGACY_KEYS)
PULL_KEYS = LEGACY_KEYS


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def account(domain: str, name: str, linkedin: str | None = None) -> Account:
    return Account(record_id=f'rec-{domain}', name=name, domain=domain, linkedin=linkedin,
                   employee_range=None, sub_niche=[], sweep_state=None, catch_all=None,
                   email_convention=None)


def ledger() -> Ledger:
    return Ledger('finder-find', FIND_REASONS, FIND_FLAGS)


def stage_dict(led: Ledger, name: str) -> dict:
    return next(s for s in led.to_dict() if s['name'] == name)


def reasons_of(led: Ledger, name: str) -> dict[str, str]:
    return {s['id']: s['reason'] for s in stage_dict(led, name)['stopped']}


def flags_of(led: Ledger, name: str) -> list[tuple[str, str, str]]:
    return [(f['id'], f['reason'], f['detail']) for f in stage_dict(led, name)['flags']]


# ------------------------------------------------------------------ models.py


def test_name_helpers() -> None:
    check("name_key folds accents, case, initials, hyphens",
          name_key('José A.', 'García-Ruiz'), 'jose garciaruiz')
    check("name_key matches across sources", name_key('Jose', 'Garcia Ruiz'),
          name_key('JOSÉ', 'García-Ruiz'))
    check("name_key drops a lone initial", name_key('J. Robert', 'Smith'), 'robert smith')
    check("name_key of blanks", name_key(None, ''), ' ')
    check("split_full_name cuts credentials", split_full_name('Jane Doe, CPM'), ('Jane', 'Doe'))
    check("split_full_name drops middle initial", split_full_name('John A. Smith'),
          ('John', 'Smith'))
    check("split_full_name drops prefix, keeps particle", split_full_name('Dr. Jane van Dyke'),
          ('Jane', 'van Dyke'))
    check("split_full_name drops trailing suffix", split_full_name('Robert Smith Jr.'),
          ('Robert', 'Smith'))
    check("split_full_name trailing credential token", split_full_name('Mary Lee CPM'),
          ('Mary', 'Lee'))
    check("split_full_name single token", split_full_name('Daniel'), ('Daniel', ''))
    check("split_full_name blank", split_full_name(None), ('', ''))
    check("split_full_name only honorific", split_full_name('Mr.'), ('', ''))


def test_linkedin_profile_url() -> None:
    check("URN url kept, URN returned",
          linkedin_profile_url('https://www.linkedin.com/in/ACwAAAxsct/?trk=x#a'),
          ('https://www.linkedin.com/in/ACwAAAxsct', 'ACwAAAxsct'))
    check("ACoAA is a URN too", linkedin_profile_url('https://linkedin.com/in/ACoAAB1'),
          ('https://www.linkedin.com/in/ACoAAB1', 'ACoAAB1'))
    check("public slug normalised", linkedin_profile_url('http://linkedin.com/in/jane-doe-1/'),
          ('https://www.linkedin.com/in/jane-doe-1', None))
    check("publicIdentifier wins over a URN",
          linkedin_profile_url('https://www.linkedin.com/in/ACwAAAxsct', 'jane-doe'),
          ('https://www.linkedin.com/in/jane-doe', None))
    check("blank publicIdentifier ignored",
          linkedin_profile_url('https://www.linkedin.com/in/jane-doe', '  '),
          ('https://www.linkedin.com/in/jane-doe', None))
    check("blank is (None, None)", linkedin_profile_url(''), (None, None))
    check("non-profile URL is (None, None)",
          linkedin_profile_url('https://www.linkedin.com/company/acme'), (None, None))


def test_record_ids() -> None:
    a = account('alpha-pm.com', 'Alpha Property Management')
    urn = SourceRecord(a, 'linkedin', 'Ann', 'Able', 'CEO',
                       linkedin='https://www.linkedin.com/in/ACwAA1', urn='ACwAA1')
    check("linkedin id uses URN", urn.ledger_id, 'li:alpha-pm.com:ACwAA1')
    slug = SourceRecord(a, 'linkedin', 'Ann', 'Able', 'CEO',
                        linkedin='https://www.linkedin.com/in/ann-able')
    check("linkedin id uses slug tail", slug.ledger_id, 'li:alpha-pm.com:ann-able')
    no_url = SourceRecord(a, 'linkedin', 'Ann', 'Able', 'CEO', seq=7)
    check("linkedin id without url uses name + seq", no_url.ledger_id,
          'li:alpha-pm.com:name-ann-able-7')
    noname = SourceRecord(a, 'linkedin', '', '', None, seq=3)
    check("linkedin id without url or name", noname.ledger_id, 'li:alpha-pm.com:noname-3')
    web = SourceRecord(a, 'website', 'Ann', 'Able', 'CEO')
    check("website id is the name key", web.ledger_id, 'web:alpha-pm.com:ann-able')
    check("full_name", web.full_name, 'Ann Able')
    check("key", web.key, 'ann able')
    found = FoundPerson(a, 'Ann', 'Able', 'CEO', None, 'C-suite', 'L4', 'Executive / Owner',
                        'linkedin, website', [urn.ledger_id, web.ledger_id])
    check("FoundPerson id is the primary record", found.ledger_id, 'li:alpha-pm.com:ACwAA1')


# ------------------------------------------------------------------ reasons.py


def test_vocabulary_shape() -> None:
    check("find stages", FIND_STAGES,
          ('account', 'identity', 'linkedin', 'website', 'extract', 'label', 'merge', 'cap',
           'result'))
    check("cap stops (2026-10-12)", FIND_REASONS['cap'],
          frozenset({'cap:over_level_cap', 'cap:over_account_cap'}))
    check("every stage has reasons", set(FIND_REASONS), set(FIND_STAGES))
    check("every stage has flags", set(FIND_FLAGS), set(FIND_STAGES))
    for name in FIND_STAGES:
        for code in FIND_REASONS[name] | FIND_FLAGS[name]:
            check(f"{code} is prefixed by its stage", code.split(':', 1)[0], name)
    check("old stages untouched", FINDER_STAGES,
          ('roster', 'rank', 'convention', 'finders', 'verify'))
    check("old reasons keyed by old stages", set(REASONS), set(FINDER_STAGES))
    check("old flags keyed by old stages", set(FLAGS), set(FINDER_STAGES))
    check("linkedin stops", FIND_REASONS['linkedin'], frozenset({
        'linkedin:no_company_linkedin', 'linkedin:budget_exceeded', 'linkedin:actor_failed',
        'linkedin:empty'}))
    check("website stops", FIND_REASONS['website'], frozenset({
        'website:model_unavailable', 'website:exa_failed', 'website:budget_exceeded',
        'website:no_team_page', 'website:model_error', 'website:no_people',
        'website:unreadable'}))
    check("extract stops", FIND_REASONS['extract'], frozenset({
        'extract:no_title', 'extract:name_not_on_page', 'extract:title_not_on_page',
        'extract:title_not_near_name', 'extract:incomplete_name', 'extract:duplicate'}))
    # 2026-10-08: the one extract flag, a team page's own printed address
    check("extract's one flag", FIND_FLAGS['extract'], frozenset({'extract:site_email'}))


# ------------------------------------------------------------------ config


# Smaller pulls (Luka, 2026-10-12): E and O return at most 15 profiles, X
# (the owners the seniority tag misses) keeps 50, and the one "Leasing" pull
# is split into L (managers and above, 10) and A (agents and consultants, 5).
# E, O and X stay the 2026-10-05 recommended filters; L and A are the 10-12
# split (commit e7cbe16b), L excluding exactly A's titles.
PULL_LIMITS = {'E': 15, 'L': 10, 'A': 5, 'O': 15, 'X': 50}
_LIMIT_KEYS = ('maxItems', 'maxItemsPerCompany')
_AGENT_TITLES = ['Leasing Agent', 'Leasing Consultant', 'Leasing Specialist',
                 'Leasing Professional', 'Leasing Associate']
LEASING_SPLIT = {
    'L': {'jobTitles': ['Leasing Manager', 'Manager of Leasing', 'Leasing Team Lead',
                        'Leasing Lead', 'Leasing Supervisor', 'Leasing Director',
                        'Director of Leasing', 'Head of Leasing', 'VP Leasing', 'VP of Leasing',
                        'Vice President of Leasing', 'SVP Leasing', 'Regional Leasing'],
          'excludeCurrentJobTitles': _AGENT_TITLES},
    'A': {'jobTitles': _AGENT_TITLES},
}


def test_pull_inputs() -> None:
    with open(os.path.join(_HERE, 'runs', '2026-10-05-persona-filter-runs.json')) as f:
        recommended = json.load(f)['recommended']
    a = account('alpha-pm.com', 'Alpha', 'https://www.linkedin.com/company/alpha-pm')
    for key in PULL_KEYS:
        want = {**recommended['common_input'], 'companies': [a.linkedin],
                **(LEASING_SPLIT.get(key) or recommended['pulls'][key])}
        want.update({k: PULL_LIMITS[key] for k in _LIMIT_KEYS})
        got = pull_input(a, key, CONFIG)
        check(f"pull {key} input is the recommended filter at its 10-12 limit", got, want)
        check(f"pull {key} has top-level maxItems", got.get('maxItems'), PULL_LIMITS[key])
        check(f"pull {key} has maxItemsPerCompany", got.get('maxItemsPerCompany'),
              PULL_LIMITS[key])
        check(f"pull {key} one_by_one", got.get('companyBatchMode'), 'one_by_one')
        check(f"pull {key} round-trips", pull_key_for_input(got, CONFIG), key)
    check("X has no excludeCurrentJobTitles",
          'excludeCurrentJobTitles' in pull_input(a, 'X', CONFIG), False)
    check("company URL kept as stored", pull_input(a, 'E', CONFIG)['companies'],
          ['https://www.linkedin.com/company/alpha-pm'])
    check("L excludes exactly A's titles",
          pull_input(a, 'L', CONFIG)['excludeCurrentJobTitles'],
          pull_input(a, 'A', CONFIG)['jobTitles'])
    check("expected profiles (L 6 + A 5 keeps the old L 11; M the live test's 22)",
          CONFIG['persona_pulls']['expected_profiles'],
          {'E': 6, 'L': 6, 'A': 5, 'O': 2, 'X': 7, 'M': 22})
    check("unknown input matches no pull", pull_key_for_input({'companies': []}, CONFIG), None)
    for kind in ('persona_profile', 'persona_pull_run', 'exa_search', 'llm_extract',
                 'llm_persona'):
        check(f"unit cost {kind} present", kind in CONFIG['unit_cost_usd'], True)
    check("old unit costs untouched", CONFIG['unit_cost_usd']['roster_profile'], 0.004)


# ------------------------------------------------------------------ pulls.py


def item(first, last, urn=None, positions=None, **extra) -> dict:
    out = {'firstName': first, 'lastName': last}
    if urn:
        out['linkedinUrl'] = f'https://www.linkedin.com/in/{urn}'
    if positions is not None:
        out['currentPositions'] = positions
    out.update(extra)
    return out


class FakeApify:
    """Answers by (company url, pull key); thread-safe call log."""

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.calls: list[tuple[str, dict, int | None]] = []
        self._lock = threading.Lock()

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None) -> ApifyRun:
        with self._lock:
            self.calls.append((actor, input, timeout_s))
        answer = self.answers.get((input['companies'][0], pull_key_for_input(input, CONFIG)))
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, ApifyRun):
            return answer
        return ApifyRun(actor=actor, status='SUCCEEDED', items=list(answer or []), usd=0.0)


ALPHA_LI = 'https://www.linkedin.com/company/alpha-pm'
GAMMA_LI = 'https://www.linkedin.com/company/gamma-rentals'


def test_parse_item() -> None:
    a = account('alpha-pm.com', 'Alpha Property Management', ALPHA_LI)
    by_slug = parse_item(a, item('Ann', 'Able', 'ACwAA1', [
        {'title': 'Board Member', 'companyName': 'Other Co',
         'companyLinkedinUrl': 'https://www.linkedin.com/company/other'},
        {'title': 'Chief Executive Officer', 'companyName': 'Alpha',
         'companyLinkedinUrl': 'https://www.linkedin.com/company/Alpha-PM/'}]), 'E', 0)
    check("slug match picks the account's position", by_slug.job_title, 'Chief Executive Officer')
    check("slug match is company_match True", by_slug.company_match, True)
    check("urn parsed", (by_slug.linkedin, by_slug.urn),
          ('https://www.linkedin.com/in/ACwAA1', 'ACwAA1'))
    check("pulls recorded", by_slug.pulls, ['E'])
    universal = parse_item(a, item('U', 'Ni', 'ACwAA9', [
        {'title': 'COO', 'companyUniversalName': 'alpha-pm'}]), 'E', 0)
    check("universal name match", universal.company_match, True)
    by_name = parse_item(a, item('Carl', 'Cash', 'ACwAA2', [
        {'title': 'CFO', 'companyName': 'The Alpha Property Management, LLC'}]), 'E', 1)
    check("normalised name match", (by_name.company_match, by_name.profile_company),
          (True, 'The Alpha Property Management, LLC'))
    other = parse_item(a, item('Pat', 'Pres', 'ACwAA3', [
        {'title': 'President', 'companyName': 'Other Realty LLC'}]), 'X', 2)
    check("another company is company_match False",
          (other.company_match, other.job_title, other.profile_company),
          (False, 'President', 'Other Realty LLC'))
    flat = parse_item(a, item('Flo', 'Flat', 'ACwAA4', title='Owner', company='Alpha'), 'X', 3)
    check("flattened title fallback", (flat.job_title, flat.company_match, flat.current),
          ('Owner', None, True))
    gone = parse_item(a, item('Gus', 'Gone', 'ACwAA5'), 'X', 4)
    check("no position at all is not current", (gone.job_title, gone.current), (None, False))
    public = parse_item(a, item('Pia', 'Pub', 'ACwAA6', [], publicIdentifier='pia-pub'), 'L', 5)
    check("publicIdentifier wins", (public.linkedin, public.urn),
          ('https://www.linkedin.com/in/pia-pub', None))
    cleaned = parse_item(a, item('Jane', 'Doe, CPM', 'ACwAA7', []), 'L', 6)
    check("names cleaned", (cleaned.first_name, cleaned.last_name), ('Jane', 'Doe'))


# The merged search (Luka, 2026-10-14): exactly the 48 titles of the live
# test (people-search-v2 test-1, score_m.py M_TITLES), in this order.
M_TITLES = [
    'Leasing Manager', 'Manager of Leasing', 'Leasing Team Lead', 'Leasing Lead',
    'Leasing Supervisor', 'Leasing Director', 'Director of Leasing', 'Head of Leasing',
    'VP Leasing', 'VP of Leasing', 'Vice President of Leasing', 'SVP Leasing', 'Regional Leasing',
    'Leasing Agent', 'Leasing Consultant', 'Leasing Specialist', 'Leasing Professional',
    'Leasing Associate',
    'Owner', 'Co-Owner', 'President', 'CEO', 'Chief Executive Officer', 'COO',
    'Chief Operating Officer', 'CFO', 'Chief Financial Officer', 'Chief', 'Founder', 'Co-Founder',
    'Designated Broker', 'Managing Broker', 'Broker/Owner', 'Broker of Record', 'Managing Partner',
    'Partner', 'Managing Member', 'Principal',
    'Operations', 'Leasing',
    'CIO', 'CMO', 'CTO', 'EVP', 'Executive VP', 'Proprietor', 'Presidente', 'Propietario']


def test_merged_pull_config() -> None:
    pulls = CONFIG['persona_pulls']
    check("active is the one merged search", active_keys(CONFIG), ('M',))
    check("M's titles: 48, in the tested order", pulls['pulls']['M']['jobTitles'], M_TITLES)
    check("48 distinct", len(set(M_TITLES)), 48)
    built = list(dict.fromkeys(pulls['pulls']['L']['jobTitles'] + pulls['pulls']['A']['jobTitles']
                               + pulls['pulls']['X']['jobTitles'] + ['Operations', 'Leasing']
                               + ['CIO', 'CMO', 'CTO', 'EVP', 'Executive VP', 'Proprietor',
                                  'Presidente', 'Propietario']))
    check("M = L + A + X + Operations, Leasing + 8 executive spellings", built, M_TITLES)
    a = account('alpha-pm.com', 'Alpha', 'https://www.linkedin.com/company/alpha-pm')
    got = pull_input(a, 'M', CONFIG)
    check("M's whole input", got, {
        'companies': ['https://www.linkedin.com/company/alpha-pm'],
        'companyBatchMode': 'one_by_one', 'profileScraperMode': 'Short ($4 per 1k)',
        'maxItems': 200, 'maxItemsPerCompany': 200, 'jobTitles': M_TITLES})
    for absent in ('seniorityLevelIds', 'excludeSeniorityLevelIds', 'excludeCurrentJobTitles'):
        check(f"M has no {absent}", absent in got, False)
    check("M round-trips", pull_key_for_input(got, CONFIG), 'M')
    check("the five stay defined for the rollback", all(k in pulls['pulls'] for k in LEGACY_KEYS),
          True)
    check("rollback is one line", active_keys(LEGACY), LEGACY_KEYS)
    check("prepull stays off and untouched", pulls['batch'],
          {'enabled': False, 'keys': ['E', 'L', 'O', 'X'], 'chunk': 10, 'ttl_days': 3})
    for bad in ([], ['M', 'M'], ['Z'], None):
        cfg = copy.deepcopy(CONFIG)
        cfg['persona_pulls']['active'] = bad
        try:
            active_keys(cfg)
            FAILURES.append(f'active {bad!r} accepted')
        except ValueError as error:
            check(f"active {bad!r} refused, naming the rollback", 'rollback' in str(error), True)


def test_run_pulls_merged() -> None:
    """One run per company with M's input; one pull row per account; the
    200 cap flags linkedin:capped; the rows key off M everywhere."""
    alpha = account('alpha-pm.com', 'Alpha Property Management', ALPHA_LI)
    beta = account('beta-homes.com', 'Beta Homes')
    gamma = account('gamma-rentals.com', 'Gamma Rentals', GAMMA_LI)
    big = [item(f'Lee{i:03d}', 'Lease', f'ACwAAL{i:03d}', [{'title': 'Leasing Agent',
                                                             'companyName': 'Alpha'}])
           for i in range(200)]
    apify = FakeApify({(ALPHA_LI, 'M'): big,
                       (GAMMA_LI, 'M'): ApifyRun(actor='x', status='FAILED', items=[], usd=0.02,
                                                 error='memory limit')})
    led = ledger()
    stage = led.stage('linkedin')
    budget = Budget(100.0, CONFIG['unit_cost_usd'])
    records, status = run_pulls([alpha, beta, gamma], stage, apify=apify, config=CONFIG,
                                budget=budget)
    led.balance()
    d = stage_dict(led, 'linkedin')
    check("one pull row per account", d['arrived'], 3)
    check("one run per company with a page, M's input",
          [(c[1]['companies'], pull_key_for_input(c[1], CONFIG)) for c in apify.calls],
          [([ALPHA_LI], 'M'), ([GAMMA_LI], 'M')])
    check("each run's input is M's", all(c[1] == pull_input(a, 'M', CONFIG)
                                         for c, a in zip(apify.calls, (alpha, gamma))), True)
    check("status keyed by M", status, {
        'alpha-pm.com': {'M': 'passed'},
        'beta-homes.com': {'M': 'linkedin:no_company_linkedin'},
        'gamma-rentals.com': {'M': 'linkedin:actor_failed'}})
    check("200 = maxItems: capped", flags_of(led, 'linkedin'),
          [('pull:alpha-pm.com:M', 'linkedin:capped', '200 items')])
    check("every agent kept (no 5-a-firm search cap)", len(records), 200)
    check("records carry pull M", {tuple(r.pulls) for r in records}, {('M',)})

    led = ledger()
    run_pulls([alpha], led.stage('linkedin'), apify=FakeApify({(ALPHA_LI, 'M'): big[:83]}),
              config=CONFIG, budget=Budget(100.0, CONFIG['unit_cost_usd']))
    led.balance()
    check("83 (the largest firm seen) is not capped", flags_of(led, 'linkedin'), [])

    led = ledger()
    apify = FakeApify({(ALPHA_LI, 'M'): []})
    run_pulls([alpha], led.stage('linkedin'), apify=apify, config=CONFIG,
              budget=Budget(0.05, CONFIG['unit_cost_usd']))
    led.balance()
    check("M's estimate (22 x $0.0025 + $0.02) is over a $0.05 cap",
          (reasons_of(led, 'linkedin'), len(apify.calls)),
          ({'pull:alpha-pm.com:M': 'linkedin:budget_exceeded'}, 0))


def test_run_pulls() -> None:
    """The five pulls, on the rollback config: today's behaviour before M."""
    alpha = account('alpha-pm.com', 'Alpha Property Management', ALPHA_LI)
    beta = account('beta-homes.com', 'Beta Homes')
    gamma = account('gamma-rentals.com', 'Gamma Rentals', GAMMA_LI)
    ann = item('Ann', 'Able', 'ACwAA1', [{'title': 'Chief Executive Officer',
                                          'companyLinkedinUrl': ALPHA_LI}])
    many = [item(f'Lee{i:02d}', 'Lease', f'ACwAAL{i:02d}', [{'title': 'Leasing Agent',
                                                              'companyName': 'Alpha'}])
            for i in range(50)]
    apify = FakeApify({
        (ALPHA_LI, 'E'): [ann, item('Carl', 'Cash', 'ACwAA2', [
            {'title': 'CFO', 'companyName': 'Alpha Property Management Inc'}])],
        (ALPHA_LI, 'L'): many,
        (ALPHA_LI, 'O'): [],
        (ALPHA_LI, 'X'): [ann, item('Gus', 'Gone', 'ACwAA5'), item('', '', None, [
            {'title': 'Owner', 'companyName': 'Alpha'}])],
        (GAMMA_LI, 'E'): RuntimeError('connection reset'),
        (GAMMA_LI, 'L'): ApifyRun(actor='x', status='FAILED', items=[], usd=0.002,
                                  error='memory limit'),
        (GAMMA_LI, 'O'): [item('Olga', 'Ops', 'ACwAAO1', [{'title': 'VP of Operations',
                                                          'companyName': 'Gamma Rentals'}])],
        (GAMMA_LI, 'X'): ApifyRun(actor='x', status='SUCCEEDED', usd=0.5, items=[
            item('Gil', 'Gamma', 'ACwAAX1', [{'title': 'Owner', 'companyName': 'Gamma'}])]),
    })
    led = ledger()
    stage = led.stage('linkedin')
    budget = Budget(100.0, CONFIG['unit_cost_usd'])
    records, status = run_pulls([alpha, beta, gamma], stage, apify=apify, config=LEGACY,
                                budget=budget)
    led.balance()
    d = stage_dict(led, 'linkedin')
    check("15 pull rows arrived", d['arrived'], 15)
    check("10 Apify runs (5 per company with a LinkedIn page)", len(apify.calls), 10)
    check("only the persona actor is called",
          {c[0] for c in apify.calls}, {'harvestapi~linkedin-company-employees'})
    check("timeout from config", {c[2] for c in apify.calls}, {900})
    per_company = {}
    for _, payload, _ in apify.calls:
        per_company.setdefault(payload['companies'][0], []).append(
            pull_key_for_input(payload, CONFIG))
    check("5 inputs per company, one per pull",
          {k: sorted(v) for k, v in per_company.items()},
          {ALPHA_LI: sorted(PULL_KEYS), GAMMA_LI: sorted(PULL_KEYS)})
    stops = reasons_of(led, 'linkedin')
    check("beta without LinkedIn page", [stops[f'pull:beta-homes.com:{k}'] for k in PULL_KEYS],
          ['linkedin:no_company_linkedin'] * len(PULL_KEYS))
    check("alpha O empty", stops['pull:alpha-pm.com:O'], 'linkedin:empty')
    check("gamma E exception is actor_failed", stops['pull:gamma-rentals.com:E'],
          'linkedin:actor_failed')
    check("gamma L FAILED is actor_failed", stops['pull:gamma-rentals.com:L'],
          'linkedin:actor_failed')
    details = {s['id']: s['detail'] for s in d['stopped']}
    check("failure detail carries status + error", details['pull:gamma-rentals.com:L'],
          'FAILED: memory limit')
    check("exception detail", details['pull:gamma-rentals.com:E'], 'ERROR: connection reset')
    check("status map", status, {
        'alpha-pm.com': {'E': 'passed', 'L': 'passed', 'A': 'linkedin:empty',
                         'O': 'linkedin:empty', 'X': 'passed'},
        'beta-homes.com': {k: 'linkedin:no_company_linkedin' for k in PULL_KEYS},
        'gamma-rentals.com': {'E': 'linkedin:actor_failed', 'L': 'linkedin:actor_failed',
                              'A': 'linkedin:empty', 'O': 'passed', 'X': 'passed'},
    })
    flags = flags_of(led, 'linkedin')
    check("alpha L capped", ('pull:alpha-pm.com:L', 'linkedin:capped', '50 items') in flags, True)
    check("duplicate flagged on X",
          ('pull:alpha-pm.com:X', 'linkedin:duplicate_profile',
           '1 already returned by an earlier pull') in flags, True)
    check("only two flags", len(flags), 2)

    alpha_records = [r for r in records if r.account is alpha]
    check("alpha records: 2 E + 50 L + 2 new X", len(alpha_records), 54)
    first = alpha_records[0]
    check("URN seen in E and X is one record", (first.ledger_id, first.pulls),
          ('li:alpha-pm.com:ACwAA1', ['E', 'X']))
    check("records in (account, pull, item) order",
          [r.ledger_id for r in records[:3]],
          ['li:alpha-pm.com:ACwAA1', 'li:alpha-pm.com:ACwAA2', 'li:alpha-pm.com:ACwAAL00'])
    gus = next(r for r in records if r.first_name == 'Gus')
    check("no current position", (gus.current, gus.job_title), (False, None))
    noname = next(r for r in alpha_records if not r.first_name)
    check("nameless item kept as a record", noname.ledger_id.startswith('li:alpha-pm.com:noname-'),
          True)
    check("gamma records", [r.first_name for r in records if r.account is gamma], ['Olga', 'Gil'])

    unit = CONFIG['unit_cost_usd']
    want = (  # run.usd when Apify reported one, else items * unit + run fee
        (2 * unit['persona_profile'] + unit['persona_pull_run'])
        + (50 * unit['persona_profile'] + unit['persona_pull_run'])
        + unit['persona_pull_run']                                      # alpha A empty
        + unit['persona_pull_run']                                      # alpha O empty
        + (3 * unit['persona_profile'] + unit['persona_pull_run'])
        + 0.0                                                           # gamma E raised: no run, no bill
        + 0.002                                                         # gamma L failed, reported
        + unit['persona_pull_run']                                      # gamma A empty
        + (1 * unit['persona_profile'] + unit['persona_pull_run'])
        + 0.5)                                                          # gamma X reported
    check("charged real or floor spend", round(budget.spent_usd, 6), round(want, 6))


def test_run_pulls_budget_and_no_token() -> None:
    alpha = account('alpha-pm.com', 'Alpha Property Management', ALPHA_LI)
    apify = FakeApify({(ALPHA_LI, k): [] for k in PULL_KEYS})
    led = ledger()
    budget = Budget(0.05, CONFIG['unit_cost_usd'])
    run_pulls([alpha], led.stage('linkedin'), apify=apify, config=LEGACY, budget=budget)
    led.balance()
    stops = reasons_of(led, 'linkedin')
    check("E fits the tiny cap", stops['pull:alpha-pm.com:E'], 'linkedin:empty')
    check("L/O/X refused by the gate",
          [stops[f'pull:alpha-pm.com:{k}'] for k in 'LOX'], ['linkedin:budget_exceeded'] * 3)
    check("refused pulls never launched", len(apify.calls), 1)

    led = ledger()
    records, status = run_pulls([alpha], led.stage('linkedin'), apify=None, config=CONFIG,
                                budget=Budget(10.0, CONFIG['unit_cost_usd']))
    led.balance()
    d = stage_dict(led, 'linkedin')
    check("no token stops every pull", {s['reason'] for s in d['stopped']},
          {'linkedin:actor_failed'})
    check("no token detail", {s['detail'] for s in d['stopped']}, {'APIFY_TOKEN not set'})
    check("no token, no records", records, [])


# ------------------------------------------------------------------ http.py


class _FakeResponse:
    def __init__(self, status, url, body: bytes, content_type: str) -> None:
        self.status, self._url, self._body = status, url, body
        self.headers = {'Content-Type': content_type}

    def geturl(self):
        return self._url

    def read(self, n=-1):
        return self._body if n is None or n < 0 else self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_urllib_get() -> None:
    delay = http_mod._BASE_DELAY_SECONDS
    http_mod._BASE_DELAY_SECONDS = 0
    seen: list = []
    try:
        def ok(request, timeout=None):
            seen.append((request.full_url, request.get_method(), request.headers))
            return _FakeResponse(200, 'https://www.final.com/team', 'Caf\xe9'.encode('latin-1'),
                                 'text/html; charset=ISO-8859-1')
        urllib.request.urlopen = ok
        page = http_mod.urllib_get('https://final.com/team')
        check("final url after redirect", page.url, 'https://www.final.com/team')
        check("charset from header", page.text, 'Caf\xe9')
        check("GET", seen[0][1], 'GET')
        check("asks for html", seen[0][2].get('Accept'), 'text/html,application/xhtml+xml')

        urllib.request.urlopen = lambda r, timeout=None: _FakeResponse(
            200, r.full_url, b'%PDF', 'application/pdf')
        check("non-text body is blank", http_mod.urllib_get('https://x.com/a.pdf').text, '')

        calls = []

        def not_found(request, timeout=None):
            calls.append(1)
            raise urllib.error.HTTPError(request.full_url, 404, 'nf', {}, None)
        urllib.request.urlopen = not_found
        check("404 returned at once", (http_mod.urllib_get('https://x.com/team').status,
                                       len(calls)), (404, 1))

        calls.clear()

        def flaky(request, timeout=None):
            calls.append(1)
            raise urllib.error.HTTPError(request.full_url, 503, 'busy', {}, None)
        urllib.request.urlopen = flaky
        check("5xx retried once", (http_mod.urllib_get('https://x.com/').status, len(calls)),
              (503, 2))

        calls.clear()

        def dead(request, timeout=None):
            calls.append(1)
            raise urllib.error.URLError('nodename nor servname')
        urllib.request.urlopen = dead
        page = http_mod.urllib_get('https://dead.example/')
        check("dead host is status 0, never raises", (page.status, page.text, len(calls)),
              (0, '', 2))
    finally:
        urllib.request.urlopen = _no_network
        http_mod._BASE_DELAY_SECONDS = delay


# ------------------------------------------------------------------ model.py


def test_model_seam() -> None:
    old = os.environ.get('OPENROUTER_API_KEY')
    os.environ['OPENROUTER_API_KEY'] = 'sk-test-SECRET'
    try:
        sent = []

        def transport(url, headers, body):
            sent.append((url, headers, body))
            return Response(200, {'choices': [{'message': {'content': '{"people": []}'}}],
                                  'usage': {'cost': 0.0012}}, '')
        m = OpenRouterModel(transport=transport)
        check("available reads the key", m.available(), True)
        check("chat returns content and usage.cost", m.chat('sys', 'user'),
              ('{"people": []}', 0.0012))
        url, headers, body = sent[0]
        from ..ingest import llm
        check("llm.py endpoint", url, llm.ENDPOINT)
        check("bearer header", headers, {'Authorization': 'Bearer sk-test-SECRET'})
        check("body", body, {'model': llm.model_name(), 'temperature': 0,
                             'messages': [{'role': 'system', 'content': 'sys'},
                                          {'role': 'user', 'content': 'user'}],
                             'usage': {'include': True}})
        m = OpenRouterModel(transport=lambda u, h, b: Response(
            200, {'choices': [{'message': {'content': 'x'}}]}, ''))
        check("no usage cost is None", m.chat('s', 'u'), ('x', None))
        m = OpenRouterModel(transport=lambda u, h, b: Response(
            401, None, 'invalid key sk-test-SECRET'))
        try:
            m.chat('s', 'u')
            FAILURES.append("non-200 should raise ModelError")
        except ModelError as error:
            check("error carries status", str(error).startswith('401: '), True)
            check("error never carries the key", 'sk-test-SECRET' in str(error), False)
        m = OpenRouterModel(transport=lambda u, h, b: Response(200, {'choices': []}, '{}'))
        try:
            m.chat('s', 'u')
            FAILURES.append("no choices should raise ModelError")
        except ModelError:
            pass
        del os.environ['OPENROUTER_API_KEY']
        check("available without key", OpenRouterModel(transport=transport).available(), False)
    finally:
        if old is None:
            os.environ.pop('OPENROUTER_API_KEY', None)
        else:
            os.environ['OPENROUTER_API_KEY'] = old

    fx = FixtureModel(extract={'alpha-pm.com': [{'name': 'Ann Able', 'title': 'CEO'}]},
                      labels={'Resident Ambassador': 'Leasing agent'}, usd_per_call=0.001)
    text, usd = fx.chat(EXTRACT_SYSTEM, 'TASK: extract_people\nACCOUNT: Alpha (x) (alpha-pm.com)\n')
    check("fixture extract by domain", (json.loads(text), usd),
          ({'people': [{'name': 'Ann Able', 'title': 'CEO'}]}, 0.001))
    text, _ = fx.chat('sys', 'TASK: label_personas\n{"n": 0, "title": "Resident Ambassador"}\n'
                             '{"n": 1, "title": "Unknown Thing"}')
    check("fixture labels only known titles", parse_jsonl(text),
          [{'n': 0, 'label': 'Leasing agent'}])
    check("fixture call log", [c[0] for c in fx.calls], ['extract_people', 'label_personas'])
    try:
        FixtureModel(fail=True).chat('s', 'TASK: extract_people\nACCOUNT: A (a.com)')
        FAILURES.append("fail=True should raise")
    except ModelError:
        pass
    check("parse_jsonl tolerance", parse_jsonl('```\n{"n":1},\nnot json\n{bad\n```'), [{'n': 1}])
    check("parse_json_object fenced",
          parse_json_object('```json\n{"people": [1]}\n```'), {'people': [1]})
    check("parse_json_object with prose", parse_json_object('Sure: {"a": 1} done'), {'a': 1})
    check("parse_json_object array is None", parse_json_object('[1, 2]'), None)
    check("parse_json_object garbage is None", parse_json_object('nope'), None)


# ------------------------------------------------------------------ teampage.py

NAV = '<html><body><nav><a>Home</a><a>Rentals</a><a>Contact</a></nav></body></html>'
ALPHA_TEAM = """<html><head><style>.ceo{color:red}</style>
<script>var team = "Fake Person CEO";</script></head><body>
<nav>Home</nav><h1>Our Team</h1>
<div class="card"><h3>Ann Able</h3><p>CEO</p></div>
<div class="card"><h3>Wendy Web</h3><p>President</p></div>
<div class="card"><h3>Carl Cash</h3><p>Chief Financial Officer</p></div>
<div class="card"><h3>Daniel</h3><p>Co-founder</p></div>
<div class="card"><h3>Pat Blank</h3></div>
<p>&ldquo;Great service!&rdquo; &amp; more</p>
</body></html>"""


class FakeFetch:
    def __init__(self, pages: dict) -> None:
        self.pages = pages
        self.calls: list[str] = []
        self._lock = threading.Lock()

    def __call__(self, url: str) -> Page:
        with self._lock:
            self.calls.append(url)
        hit = self.pages.get(url)
        if hit is None:
            return Page(status=404, url=url, text='')
        status, final, html = hit
        return Page(status=status, url=final, text=html, content_type='text/html')


class FakeExa:
    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.calls: list[tuple[str, dict, dict]] = []
        self._lock = threading.Lock()

    def __call__(self, url, headers, body) -> Response:
        with self._lock:
            self.calls.append((url, headers, body))
        return self.answers[body['includeDomains'][0]]


def test_html_to_text() -> None:
    text = html_to_text(ALPHA_TEAM)
    check("script text dropped", 'Fake Person' in text, False)
    check("style text dropped", 'color' in text, False)
    check("blocks on their own lines", 'Ann Able\nCEO' in text, True)
    check("charrefs converted", '“Great service!” & more' in text, True)
    check("people words found", page_has_people(text, CONFIG['team_pages']['keywords']), True)
    check("nav only has no people words",
          page_has_people(html_to_text(NAV), CONFIG['team_pages']['keywords']), False)
    check("keywords match whole words only", page_has_people('ceos and vpx', ['ceo', 'vp']), False)
    check("multi-word keyword", page_has_people('Our Vice President', ['vice president']), True)


def test_gather_pages_redirect() -> None:
    beta = account('beta-homes.com', 'Beta Homes')
    fetch = FakeFetch({
        'https://beta-homes.com/': (200, 'https://www.betaliving.com/', NAV),
        'https://betaliving.com/about': (200, 'https://www.betaliving.com/about',
                                         '<p>Rita Rent, Head of Leasing</p>'),
        'https://betaliving.com/about-us': (200, 'https://www.betaliving.com/about',
                                            '<p>Rita Rent, Head of Leasing</p>'),
        'https://betaliving.com/team': (403, 'https://betaliving.com/team', ''),
    })
    pages, info = gather_pages(beta, fetch=fetch, config=CONFIG)
    check("redirect info", info, {'final_host': 'betaliving.com', 'redirected': True, 'errors': 1,
                                  'unreadable': False})
    check("paths fetched on the final host",
          [u for u in fetch.calls[1:] if not u.startswith('https://betaliving.com/')], [])
    check("old host /about never fetched", 'https://beta-homes.com/about' in fetch.calls, False)
    check("one page after url dedupe", [p.url for p in pages], ['https://www.betaliving.com/about'])
    check("page text converted", pages[0].text, 'Rita Rent, Head of Leasing')


def test_validate_rows() -> None:
    page = 'Ann Able\nCEO\nJosé Peña – VP’s Office\nDaniel\nCo-founder'
    rows = [
        {'name': 'Ann Able', 'title': 'CEO'},
        {'name': 'Jose Pena', 'title': "VP's Office"},
        {'name': 'Ghost Person', 'title': 'COO'},
        {'name': 'Ann Able', 'title': 'Chief Strategy Officer'},
        {'name': 'Daniel', 'title': 'Co-founder'},
        {'name': 'ann  able', 'title': 'ceo'},
        {'name': 'Pat Blank', 'title': ''},
        'junk',
    ]
    check("codes in order", [code for _, code in validate_rows(rows, page)], [
        None, None, 'extract:name_not_on_page', 'extract:title_not_on_page',
        'extract:incomplete_name', 'extract:duplicate', 'extract:no_title',
        'extract:name_not_on_page'])

    # a cheap model shifting a team grid by one: every name and every title
    # is on the page, but each title belongs to the next person
    grid = ('Ann Able\nChief Executive Officer\nWendy Web\nDirector of Leasing\n'
            'Carl Cash\nChief Financial Officer')
    shifted = [{'name': 'Ann Able', 'title': 'Director of Leasing'},
               {'name': 'Wendy Web', 'title': 'Chief Financial Officer'},
               {'name': 'Carl Cash', 'title': 'Chief Executive Officer'}]
    check("shifted grid: every pair stops", [c for _, c in validate_rows(shifted, grid)],
          ['extract:title_not_near_name'] * 3)
    right = [{'name': 'Ann Able', 'title': 'Chief Executive Officer'},
             {'name': 'Wendy Web', 'title': 'Director of Leasing'},
             {'name': 'Carl Cash', 'title': 'Chief Financial Officer'}]
    check("right grid: every pair passes", [c for _, c in validate_rows(right, grid)],
          [None] * 3)
    check("title before the name still passes",
          [c for _, c in validate_rows([{'name': 'Rita Rent', 'title': 'President'}],
                                       'Our President\nRita Rent\nfounded the firm')], [None])
    far = 'Rita Rent\n' + 'x ' * 200 + 'President'
    check("a title far from the name stops",
          [c for _, c in validate_rows([{'name': 'Rita Rent', 'title': 'President'}], far)],
          ['extract:title_not_near_name'])


def test_build_message() -> None:
    a = account('alpha-pm.com', 'Alpha')
    pages = [Page(200, 'https://alpha-pm.com/team', 'x' * 50),
             Page(200, 'https://alpha-pm.com/about', 'y' * 50)]
    message, truncated = build_extract_message(a, pages, 10_000)
    check("header", message.splitlines()[:3],
          ['TASK: extract_people', 'ACCOUNT: Alpha (alpha-pm.com)',
           '=== PAGE https://alpha-pm.com/team ==='])
    check("not truncated", truncated, False)
    message, truncated = build_extract_message(a, pages, 120)
    check("truncated at max_chars", (len(message), truncated), (120, True))


def _site_fixture():
    alpha = account('alpha-pm.com', 'Alpha Property Management')
    beta = account('beta-homes.com', 'Beta Homes')
    gamma = account('gamma-rentals.com', 'Gamma Rentals')
    delta = account('delta-realty.com', 'Delta Realty')
    eps = account('epsilon-pm.com', 'Epsilon PM')
    zeta = account('zeta-pm.com', 'Zeta PM')
    fetch = FakeFetch({
        'https://alpha-pm.com/': (200, 'https://alpha-pm.com/', NAV),
        'https://alpha-pm.com/team': (200, 'https://alpha-pm.com/team', ALPHA_TEAM),
        'https://beta-homes.com/': (200, 'https://betaliving.com/', NAV),
        'https://betaliving.com/about': (200, 'https://betaliving.com/about',
                                         '<p>Rita Rent, Head of Leasing</p>'),
        'https://zeta-pm.com/leadership': (200, 'https://zeta-pm.com/leadership',
                                           '<p>Our president welcomes you</p>'),
    })
    exa = FakeExa({
        'gamma-rentals.com': Response(200, {
            'results': [{'url': 'https://gamma-rentals.com/x/leaders',
                         'text': 'Leadership\nGina Gamma — Owner'},
                        {'url': 'https://gamma-rentals.com/blog', 'text': 'Pet tips'}],
            'costDollars': {'total': 0.005}}, ''),
        'delta-realty.com': Response(200, {'results': []}, ''),
        'epsilon-pm.com': Response(402, {'error': 'NO_MORE_CREDITS'},
                                   '{"error":"NO_MORE_CREDITS"}'),
    })
    model = FixtureModel(extract={
        'alpha-pm.com': [
            {'name': 'Ann Able', 'title': 'CEO', 'page': 'https://alpha-pm.com/team'},
            {'name': 'Wendy Web', 'title': 'President'},
            {'name': 'Ghost Person', 'title': 'COO'},
            {'name': 'Carl Cash', 'title': 'Chief Strategy Officer'},
            {'name': 'Daniel', 'title': 'Co-founder'},
            {'name': 'Ann Able', 'title': 'CEO'},
            {'name': 'Pat Blank', 'title': ''},
            {'name': 'Fake Person', 'title': 'CEO'},
        ],
        'beta-homes.com': [{'name': 'Rita Rent', 'title': 'Head of Leasing'}],
        'gamma-rentals.com': [{'name': 'Gina Gamma', 'title': 'Owner'}],
        'zeta-pm.com': [],
    }, usd_per_call=0.002)
    return [alpha, beta, gamma, delta, eps, zeta], fetch, exa, model


def test_read_team_pages() -> None:
    accounts, fetch, exa, model = _site_fixture()
    led = ledger()
    budget = Budget(10.0, CONFIG['unit_cost_usd'])
    records, status = read_team_pages(
        accounts, led.stage('website'), led.stage('extract'), fetch=fetch, exa_transport=exa,
        model=model, config=CONFIG, budget=budget, exa_key='exa-SECRET')
    led.balance()
    check("status per account", status, {
        'alpha-pm.com': 'passed', 'beta-homes.com': 'passed', 'gamma-rentals.com': 'passed',
        'delta-realty.com': 'website:no_team_page', 'epsilon-pm.com': 'website:exa_failed',
        'zeta-pm.com': 'website:no_people'})
    details = {s['id']: s['detail'] for s in stage_dict(led, 'website')['stopped']}
    check("402 detail says credits", details['site:epsilon-pm.com'].startswith('credits'), True)
    check("key never in a detail", any('exa-SECRET' in d for d in details.values()), False)
    flags = flags_of(led, 'website')
    check("redirect flagged with final host",
          ('site:beta-homes.com', 'website:redirected', 'betaliving.com') in flags, True)
    check("exa used flagged for gamma and delta",
          sorted(f[0] for f in flags if f[1] == 'website:exa_used'),
          ['site:delta-realty.com', 'site:gamma-rentals.com'])
    check("Exa only where no usual page had people words",
          sorted(c[2]['includeDomains'][0] for c in exa.calls),
          ['delta-realty.com', 'epsilon-pm.com', 'gamma-rentals.com'])
    gamma_call = next(c for c in exa.calls if c[2]['includeDomains'][0] == 'gamma-rentals.com')
    check("Exa request", (gamma_call[0], gamma_call[1], gamma_call[2]), (
        'https://api.exa.ai/search', {'x-api-key': 'exa-SECRET'},
        {'query': 'Gamma Rentals leadership team', 'numResults': 3,
         'includeDomains': ['gamma-rentals.com'],
         'contents': {'text': {'maxCharacters': 15000}}}))
    check("beta paths moved to the final host",
          'https://betaliving.com/about' in fetch.calls
          and 'https://beta-homes.com/about' not in fetch.calls, True)

    alpha_message = next(u for t, u in model.calls if 'ACCOUNT: Alpha' in u)
    check("script text never reaches the model", 'Fake Person' in alpha_message, False)
    check("nav-only homepage not sent", 'PAGE https://alpha-pm.com/ ===' in alpha_message, False)
    check("one model call per account with pages", len(model.calls), 4)

    xr = reasons_of(led, 'extract')
    check("extract stops", {k: v for k, v in xr.items() if k.startswith('xr:alpha-pm.com')}, {
        'xr:alpha-pm.com:2': 'extract:name_not_on_page',
        'xr:alpha-pm.com:3': 'extract:title_not_on_page',
        'xr:alpha-pm.com:4': 'extract:incomplete_name',
        'xr:alpha-pm.com:5': 'extract:duplicate',
        'xr:alpha-pm.com:6': 'extract:no_title',
        'xr:alpha-pm.com:7': 'extract:name_not_on_page'})
    check("extract arrived = rows returned", stage_dict(led, 'extract')['arrived'], 10)
    check("records", [(r.account.domain, r.full_name, r.job_title, r.source) for r in records], [
        ('alpha-pm.com', 'Ann Able', 'CEO', 'website'),
        ('alpha-pm.com', 'Wendy Web', 'President', 'website'),
        ('beta-homes.com', 'Rita Rent', 'Head of Leasing', 'website'),
        ('gamma-rentals.com', 'Gina Gamma', 'Owner', 'website')])
    check("page url from row, else first page",
          [r.page_url for r in records[:3]],
          ['https://alpha-pm.com/team', 'https://alpha-pm.com/team',
           'https://betaliving.com/about'])
    check("website records carry no LinkedIn", {(r.linkedin, r.company_match) for r in records},
          {(None, None)})
    check("budget: Exa actual + estimate, 4 extractions at 0.002",
          {k: round(v, 6) for k, v in budget.by_kind.items()},
          {'exa_search': round(0.005 + CONFIG['unit_cost_usd']['exa_search'], 6),
           'llm_extract': 0.008})


def test_read_team_pages_stops() -> None:
    accounts, fetch, exa, _ = _site_fixture()
    for label, model, use_model in (('unavailable', FixtureModel(available=False), True),
                                    ('no-model flag', FixtureModel(), False),
                                    ('model None', None, True)):
        fetch.calls.clear()
        exa.calls.clear()
        led = ledger()
        _, status = read_team_pages(
            accounts, led.stage('website'), led.stage('extract'), fetch=fetch,
            exa_transport=exa, model=model, config=CONFIG,
            budget=Budget(10.0, CONFIG['unit_cost_usd']), exa_key='k', use_model=use_model)
        led.balance()
        check(f"{label}: every account model_unavailable", set(status.values()),
              {'website:model_unavailable'})
        check(f"{label}: no fetch, no Exa", (fetch.calls, exa.calls), ([], []))

    led = ledger()
    _, status = read_team_pages(
        accounts, led.stage('website'), led.stage('extract'), fetch=fetch, exa_transport=exa,
        model=FixtureModel(fail=True), config=CONFIG,
        budget=Budget(10.0, CONFIG['unit_cost_usd']), exa_key=None)
    led.balance()
    check("model failure and missing Exa key", status, {
        'alpha-pm.com': 'website:model_error', 'beta-homes.com': 'website:model_error',
        'gamma-rentals.com': 'website:exa_failed', 'delta-realty.com': 'website:exa_failed',
        'epsilon-pm.com': 'website:exa_failed', 'zeta-pm.com': 'website:model_error'})
    details = {s['id']: s['detail'] for s in stage_dict(led, 'website')['stopped']}
    check("missing key detail", details['site:gamma-rentals.com'], 'EXA_API_KEY not set')

    led = ledger()
    unparseable = FixtureModel()
    unparseable.chat = lambda system, user: ('I could not find anyone.', None)
    _, status = read_team_pages(
        accounts[:1], led.stage('website'), led.stage('extract'), fetch=fetch,
        exa_transport=exa, model=unparseable, config=CONFIG,
        budget=Budget(10.0, CONFIG['unit_cost_usd']), exa_key='k')
    led.balance()
    check("unparseable reply is model_error", status, {'alpha-pm.com': 'website:model_error'})

    led = ledger()
    tight = Budget(CONFIG['unit_cost_usd']['llm_extract'] * 1.5, CONFIG['unit_cost_usd'])
    _, status = read_team_pages(
        [accounts[0], accounts[1], accounts[2]], led.stage('website'), led.stage('extract'),
        fetch=fetch, exa_transport=exa, model=FixtureModel(extract={'alpha-pm.com': []}),
        config=CONFIG, budget=tight, exa_key='k')
    led.balance()
    # reach leak 2026-10-09: the cap gates Exa, never the ~$0.003 extraction
    check("budget gates Exa, never the extraction", status, {
        'alpha-pm.com': 'website:no_people', 'beta-homes.com': 'website:no_people',
        'gamma-rentals.com': 'website:budget_exceeded'})

    led = ledger()
    small = json.loads(json.dumps(CONFIG))
    small['team_pages']['max_chars'] = 200
    _, status = read_team_pages(
        accounts[:1], led.stage('website'), led.stage('extract'), fetch=fetch,
        exa_transport=exa, model=FixtureModel(extract={'alpha-pm.com': []}), config=small,
        budget=Budget(10.0, CONFIG['unit_cost_usd']), exa_key='k')
    led.balance()
    check("truncation flagged", [f[1] for f in flags_of(led, 'website')], ['website:truncated'])


TESTS = (
    test_name_helpers, test_linkedin_profile_url, test_record_ids, test_vocabulary_shape,
    test_pull_inputs, test_merged_pull_config, test_parse_item, test_run_pulls_merged,
    test_run_pulls, test_run_pulls_budget_and_no_token,
    test_urllib_get, test_model_seam, test_html_to_text, test_gather_pages_redirect,
    test_validate_rows, test_build_message, test_read_team_pages, test_read_team_pages_stops,
)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as error:  # one broken test must not hide the others
            FAILURES.append(f"{fn.__name__} raised {type(error).__name__}: {error}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} finder source tests passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
