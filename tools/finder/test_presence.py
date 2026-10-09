"""
Tests for `presence.py`, the strong-presence check (Luka, 2026-10-08).
Stdlib only, zero network: every Apify call is answered from
`fixtures/presence/` (field shapes copied from a 3-profile live read of
the three harvestapi actors on 2026-10-08).

    python3 -m tools.finder.test_presence
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone

from ..ingest import report as report_mod
from . import presence
from .config import load as load_config
from .models import ApifyRun
from .reasons import PRESENCE_FLAGS, PRESENCE_REASONS, PRESENCE_STAGES

FAILURES: list[str] = []
_FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'presence')
TODAY = '2026-10-08'


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _run(cap_usd=None, apify=None, cache=True):
    tmp = tempfile.mkdtemp()
    cfg = load_config()
    fx = apify or presence.FixtureApify(_FX, cfg)
    code, rep = presence.run_presence(
        needed=os.path.join(_FX, 'needed.json'), label='t', cap_usd=cap_usd, apify=fx,
        today=TODAY, cache_dir=os.path.join(_FX, 'cache') if cache else tmp,
        runs_directory=tmp, config=cfg)
    with open(os.path.join(tmp, f'{TODAY}-t-presence-facts.json')) as f:
        facts = json.load(f)
    shutil.rmtree(tmp)
    return code, rep, facts, fx


def _verdicts(rep) -> dict:
    return {r['record_id']: r.get('verdict') or r.get('stop') for r in rep['report']['rows']}


# ------------------------------------------------------------------ units


def test_vocabulary() -> None:
    check('one stage', set(PRESENCE_REASONS), set(PRESENCE_STAGES))
    check('flags name the same stage', set(PRESENCE_FLAGS), set(PRESENCE_STAGES))


def test_urls_and_urns() -> None:
    check('norm_url', presence.norm_url('https://www.LinkedIn.com/in/Jane-Doe/?x=1'),
          'linkedin.com/in/jane-doe')
    check('a slug URL goes to urls', presence.profile_key('https://www.linkedin.com/in/jane-doe'),
          ('url', 'https://www.linkedin.com/in/jane-doe'))
    check('a URN URL goes to profileIds',
          presence.profile_key('https://www.linkedin.com/in/ACwAAB_HAL_URN/'),
          ('id', 'ACwAAB_HAL_URN'))


def test_same_company() -> None:
    need = {'company_name': 'Acme Property Management',
            'company_linkedin': 'https://www.linkedin.com/company/acme-pm/'}
    check('the company page slug', presence.same_company(
        {'companyName': 'Something Else', 'companyLinkedinUrl': 'https://linkedin.com/company/acme-pm'},
        need), True)
    check('the universal name', presence.same_company(
        {'companyName': 'x', 'companyUniversalName': 'acme-pm'}, need), True)
    check('the name, legal words dropped', presence.same_company(
        {'companyName': 'Acme Property Management, LLC'}, need), True)
    check('a name prefix of 6+ characters', presence.same_company(
        {'companyName': 'Acme Property Management Texas'}, need), True)
    check('another company', presence.same_company(
        {'companyName': 'Zeta Communities', 'companyUniversalName': 'zeta'}, need), False)
    check('a short prefix never matches', presence.same_company(
        {'companyName': 'Bay'}, {'company_name': 'Baymont Partners'}), False)
    check('a blank Attio name never matches', presence.same_company(
        {'companyName': 'Acme'}, {'company_name': ''}), False)
    # Bug 12 (2026-10-09): a blank company on a current position is no
    # evidence of leaving, and the account's company page name is a second
    # name to match (the three li-pool3 owners read `left`).
    check('a blank position company reads as still there',
          [presence.same_company({'companyName': c}, need) for c in ('', '  ', None)],
          [True, True, True])
    for li, attio, page in (
            ('Professional Real Estate Appraisal', 'Preas Inc.',
             'https://www.linkedin.com/company/professional-real-estate-appraisal-services'),
            ('Imperium, LLC', 'RealWise Property Management',
             'https://www.linkedin.com/company/imperium-llc')):
        check(f'{li} is the page {page.rsplit("/", 1)[-1]}', presence.same_company(
            {'companyName': li}, {'company_name': attio, 'company_linkedin': page}), True)
    check('another firm matches neither the name nor the page', presence.same_company(
        {'companyName': 'Zeta Communities'}, need), False)
    check('a numeric page names nobody', presence.same_company(
        {'companyName': '10237494'}, {'company_name': 'Acme',
                                       'company_linkedin': 'https://www.linkedin.com/company/10237494'}),
          False)
    # 2026-10-09: the same firm under another name is not a leaver.
    for li, attio in (('The Hamilton Companies', 'The Hamilton Company'),
                      ('Bay Management, LLC', 'Bay Property Management Group Austin'),
                      ('SF Trinity Enterprises, LLC', 'Trinity Sf'),
                      ('domino realty managment', 'Domino Realty Management Company'),
                      ('RST and Associates LLC', 'RST & Associates'),
                      ('Professional Real Estate Appraisal Services', 'Preas Inc.')):
        check(f'{li} is {attio}', presence.same_company({'companyName': li}, {'company_name': attio}), True)
    for li, attio in (("Caleb's Heart Ministries", 'Real Property Management Colorado'),
                      ('Swiss Life Immopulse', 'MW Real Estate'),
                      ('Manna Capital', 'Crescent Heights')):
        check(f'{li} is not {attio}', presence.same_company({'companyName': li}, {'company_name': attio}), False)


def test_judge_profile() -> None:
    need = {'company_name': 'Acme', 'company_linkedin': ''}
    at = [{'companyName': 'Acme'}]
    check('no item: weak, flagged', presence.judge_profile(None, need)[::2],
          ('weak', 'presence:profile_missing'))
    check('no current position: weak, flagged',
          presence.judge_profile({'currentPosition': []}, need)[::2],
          ('weak', 'presence:no_current_position'))
    check('another company: left', presence.judge_profile(
        {'currentPosition': [{'companyName': 'Other'}], 'connectionsCount': 5000}, need)[0], 'left')
    check('a blank current company is never left (RST & Associates, bug 12)', presence.judge_profile(
        {'currentPosition': [{'companyName': ''}], 'connectionsCount': 5000},
        {'company_name': 'RST & Associates',
         'company_linkedin': 'https://www.linkedin.com/company/rst-associates'})[0], 'strong')
    check('500 connections exactly: strong', presence.judge_profile(
        {'currentPosition': at, 'connectionsCount': 500}, need)[0], 'strong')
    check('499: read the activity', presence.judge_profile(
        {'currentPosition': at, 'connectionsCount': 499}, need)[0], None)
    check('the reason never carries the count', '1234' in presence.judge_profile(
        {'currentPosition': at, 'connectionsCount': 1234}, need)[1], False)


CASED = 'https://www.linkedin.com/in/ACwAAAjK4lMBMvlmGNm9V_2PFLQmGXYJFaR21uA'
LOWER = 'https://www.linkedin.com/in/acwaaajk4lmbmvlmgnm9v_2pflqmgxyjfar21ub'
# The error item the live scraper returned 94 times on 2026-10-09, keys as read.
ERROR_ITEM = {'status': 400, 'error': 'You need to provide at least one valid argument: '
                                      'url, publicIdentifier, or profileId',
              'originalQuery': {'profileId': 'acwaaajk4lmbmvlmgnm9v_2pflqmgxyjfar21ub'},
              'free': True, 'element': None, 'entityId': None, 'liUrl': None,
              'requestId': 'r-1', 'retries': 0}


def test_scraper_error_item() -> None:
    """THE BUG (2026-10-09): the scraper answers an id it cannot read with
    an error item, and `judge_profile` read it as a profile with no current
    position. 94 of 114 people graded weak that way, silently."""
    need = {'company_name': 'Acme', 'company_linkedin': '',
            'linkedin': 'https://www.linkedin.com/in/jane-doe'}
    check('an error item is the profile missing, never no current position',
          presence.judge_profile(ERROR_ITEM, need),
          ('weak', 'profile not returned by the scraper', 'presence:profile_missing'))
    check('an item with none of the profile fields is missing too',
          presence.judge_profile({'originalQuery': {'url': need['linkedin']}}, need)[::2],
          ('weak', 'presence:profile_missing'))
    check('a real profile with an empty position list is not an error item',
          presence.scraper_error({'currentPosition': []}), False)
    verdict, why, flag = presence.judge_profile(ERROR_ITEM, dict(need, linkedin=LOWER))
    check('a lowercased member id: weak, its own flag', (verdict, flag),
          ('weak', 'presence:bad_linkedin_id'))
    check('...and the why names the cause', 'lowercase' in why and 'case-sensitive' in why, True)
    check('acoaa ids too, and no item at all', presence.judge_profile(
        None, dict(need, linkedin='https://www.linkedin.com/in/acoaabcdef'))[2],
        'presence:bad_linkedin_id')
    check('a member id with its case is a plain missing profile',
          presence.judge_profile(ERROR_ITEM, dict(need, linkedin=CASED))[2],
          'presence:profile_missing')
    check('lowercased_member_id', [presence.lowercased_member_id(u) for u in
                                   (LOWER, CASED, 'https://www.linkedin.com/in/jane-doe', None)],
          [True, False, False, False])


def test_experience_fallback() -> None:
    """The scraper leaves `currentPosition: []` when the current role has
    no dates (8 of 20 live profiles, 2026-10-09); the role is in
    `experience` with no endDate."""
    need = {'company_name': 'Acme', 'company_linkedin': 'https://www.linkedin.com/company/acme-pm'}

    def role(company, end, universal=''):
        return {'companyName': company, 'companyUniversalName': universal,
                'companyLinkedinUrl': '', 'position': 'Owner', 'startDate': None, 'endDate': end}

    ended = {'month': 'Jan', 'year': 2016, 'text': 'Jan 2016'}
    check('undated role at the account, 500+: strong', presence.judge_profile(
        {'currentPosition': [], 'experience': [role('Acme', None)], 'connectionsCount': 900},
        need)[0], 'strong')
    check('matched by the company universal name too', presence.judge_profile(
        {'currentPosition': [], 'experience': [role('x', None, 'acme-pm')], 'connectionsCount': 900},
        need)[0], 'strong')
    check('undated role at the account, under 500: read the activity', presence.judge_profile(
        {'currentPosition': [], 'experience': [role('Acme', None)], 'connectionsCount': 40},
        need)[0], None)
    check('an endDate of "Present" counts as current', presence.judge_profile(
        {'currentPosition': [], 'experience': [role('Acme', {'text': 'Present'})],
         'connectionsCount': 900}, need)[0], 'strong')
    check('only ended roles: no current position', presence.judge_profile(
        {'currentPosition': [], 'experience': [role('Acme', ended)], 'connectionsCount': 900},
        need)[::2], ('weak', 'presence:no_current_position'))
    check('an undated role elsewhere only: left', presence.judge_profile(
        {'currentPosition': [], 'experience': [role('Other Co', None), role('Acme', ended)],
         'connectionsCount': 900}, need)[0], 'left')
    check('currentPosition wins when it has entries', presence.judge_profile(
        {'currentPosition': [{'companyName': 'Acme'}], 'experience': [role('Other Co', None)],
         'connectionsCount': 900}, need)[0], 'strong')


class _CaseSensitiveScraper:
    """The live profile scraper as read on 2026-10-09: a member id is read
    only in its own case; a lowercased one gets a free error item."""

    def __init__(self, cfg) -> None:
        self._cfg = cfg['presence']
        self.calls: list = []

    def run_actor(self, actor, input, *, timeout_s=None):
        self.calls.append((actor, json.loads(json.dumps(input))))
        items = []
        if actor == self._cfg['profile_actor']:
            for pid in input.get('profileIds') or []:
                if pid == pid.lower():
                    items.append({**ERROR_ITEM, 'originalQuery': {'profileId': pid}})
                else:
                    items.append({'id': pid, 'publicIdentifier': 'ann-cased', 'connectionsCount': 900,
                                  'currentPosition': [{'companyName': 'Acme'}],
                                  'originalQuery': {'profileId': pid}})
            for url in input.get('urls') or []:
                items.append({'publicIdentifier': 'jane-doe', 'linkedinUrl': url,
                              'connectionsCount': 900, 'currentPosition': [],
                              'experience': [{'companyName': 'Acme', 'endDate': None}],
                              'originalQuery': {'url': url}})
        return ApifyRun(actor=actor, status='SUCCEEDED', items=items, usd=0.0)


def test_case_kept_end_to_end() -> None:
    """The URL goes to the actor exactly as stored: a member id keeps its
    case, a lowercased one comes back as an error item and grades
    `presence:bad_linkedin_id`, and error items are never charged."""
    cfg = load_config()
    base = {'account_id': 'acct-1', 'level': 'L4', 'company_name': 'Acme',
            'company_linkedin': '', 'company_domain': 'acme.com'}
    needed = [dict(base, record_id='p-cased', linkedin=CASED),
              dict(base, record_id='p-lower', linkedin=LOWER),
              dict(base, record_id='p-slug', linkedin='https://www.linkedin.com/in/Jane-Doe')]
    fx = _CaseSensitiveScraper(cfg)
    tmp = tempfile.mkdtemp()
    try:
        code, rep = presence.run_presence(needed=needed, label='case', apify=fx, today=TODAY,
                                          cache_dir=tmp, runs_directory=tmp, config=cfg)
    finally:
        shutil.rmtree(tmp)
    check('case run: exit 0, balanced', (code, rep['balanced']), (0, True))
    ids = [i['profileIds'] for _a, i in fx.calls if 'profileIds' in i]
    urls = [i['urls'] for _a, i in fx.calls if 'urls' in i]
    check('member ids sent with their case, as stored',
          ids, [[CASED.rsplit('/', 1)[1], LOWER.rsplit('/', 1)[1]]])
    check('a slug URL sent as given', urls, [['https://www.linkedin.com/in/Jane-Doe']])
    check('verdicts', _verdicts(rep), {'p-cased': 'strong', 'p-lower': 'weak', 'p-slug': 'strong'})
    flags = {(f['id'], f['reason']) for f in rep['stages'][0]['flags']}
    check('the lowercased id is flagged bad_linkedin_id', flags,
          {('p-lower', 'presence:bad_linkedin_id')})
    check('the error item is not charged: 2 profile reads, no activity read',
          round((rep.get('cost') or {}).get('total_usd', -1), 6),
          round(2 * cfg['unit_cost_usd']['presence_profile'], 6))


def test_activity_window() -> None:
    from datetime import date
    since = date(2026, 7, 10)
    check('a post inside 90 days', presence.posted_since(
        [{'postedAt': {'date': '2026-07-10T00:00:00Z'}}], since), True)
    check('a post before', presence.posted_since(
        [{'postedAt': {'date': '2026-07-09T23:59:00Z'}}], since), False)
    check('a comment inside', presence.commented_since([{'createdAt': '2026-10-01T00:00:00Z'}], since),
          True)
    check('no items', presence.commented_since([], since), False)


# ----------------------------------------------------------- the fixture run


def test_fixture_run() -> None:
    code, rep, facts, fx = _run()
    check('exit 0', code, 0)
    check('balanced', rep['balanced'], True)
    check('every row lands where it should', _verdicts(rep), {
        'p-conn': 'strong', 'p-post': 'strong', 'p-comment': 'strong', 'p-quiet': 'weak',
        'p-left': 'left', 'p-missing': 'weak', 'p-nopos': 'weak', 'p-urn': 'strong',
        'p-nourl': 'presence:no_url', 'p-conn@row-10': 'presence:duplicate',
        'p-cached': 'strong', 'row-12': 'presence:bad_input'})
    stage = rep['stages'][0]
    check('arrived = passed + stopped', (stage['arrived'], stage['passed'], len(stage['stopped'])),
          (12, 9, 3))
    flags = {(f['id'], f['reason']) for f in stage['flags']}
    check('flags', flags, {('p-cached', 'presence:cached'), ('p-missing', 'presence:profile_missing'),
                           ('p-nopos', 'presence:no_current_position')})
    check('verdict counts', rep['report']['verdicts'], {'strong': 5, 'weak': 3, 'left': 1})

    # Which actors read whom: one profile read each, URNs as profileIds;
    # posts only for the under-500 people still there; comments only for
    # whoever had no recent post.
    calls = [(a.split('~')[1], i) for a, i in fx.calls]
    urls = [c[1].get('urls') for c in calls if c[0] == 'linkedin-profile-scraper' and 'urls' in c[1]]
    ids = [c[1].get('profileIds') for c in calls if 'profileIds' in c[1]]
    check('one slug read', len(urls), 1)
    check('slug read covers the 7 uncached people with a slug URL', len(urls[0]), 7)
    check('URN read', ids, [['ACwAAB_HAL_URN']])
    posts = [c[1] for c in calls if c[0] == 'linkedin-profile-posts']
    check('posts: the 3 under 500, by their profile URL', posts[0]['targetUrls'], [
        'https://www.linkedin.com/in/bo-post', 'https://www.linkedin.com/in/cy-comment',
        'https://www.linkedin.com/in/di-quiet'])
    check('posts: 90 days back, 1 post', (posts[0]['postedLimitDate'], posts[0]['maxPosts']),
          ('2026-07-10', 1))
    comments = [c[1] for c in calls if c[0] == 'linkedin-profile-comments']
    check('comments: only those with no recent post', comments[0]['profiles'], [
        'https://www.linkedin.com/in/cy-comment', 'https://www.linkedin.com/in/di-quiet'])

    # The facts file is the planner's --facts input: R1 shape, 30 days.
    rows = {f['record_id']: f for f in facts['facts']}
    check('one fact per verdict', len(rows), 9)
    check('fact shape', {k: rows['p-conn'][k] for k in
                         ('scope', 'name', 'value', 'found_at', 'expires_at', 'account_id')},
          {'scope': 'person', 'name': 'linkedin_presence', 'value': 'strong',
           'found_at': TODAY, 'expires_at': '2026-11-07', 'account_id': 'acct-1'})
    check('a cached verdict keeps its own dates',
          (rows['p-cached']['found_at'], rows['p-cached']['expires_at']),
          ('2026-09-20', '2026-10-20'))
    dump = json.dumps(facts) + json.dumps(rep['report']['rows'])
    check('only verdicts stored: no connection counts', any(n in dump for n in ('1200', '499', '310')),
          False)

    # The planner reads it unchanged (the cross-package contract).
    from tools.planner import facts as planner_facts
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, 'p.json')
    with open(path, 'w') as f:
        json.dump(facts, f)
    index = planner_facts.load([path], datetime(2026, 10, 9, tzinfo=timezone.utc))
    shutil.rmtree(tmp)
    check('planner reads every verdict', {rid: v['linkedin_presence'].value
                                          for rid, v in index.person.items()},
          {rid: f['value'] for rid, f in rows.items()})


def test_budget() -> None:
    code, rep, facts, fx = _run(cap_usd=0)
    got = _verdicts(rep)
    check('cap 0: no read at all', [c for c in fx.calls], [])
    check('cap 0: the cached verdict still passes', got['p-cached'], 'strong')
    check('cap 0: everyone else needing a read stops budget_exceeded',
          sorted(r for r, v in got.items() if v == 'presence:budget_exceeded'),
          ['p-comment', 'p-conn', 'p-left', 'p-missing', 'p-nopos', 'p-post', 'p-quiet', 'p-urn'])
    check('cap 0: still balanced', rep['balanced'], True)
    code, rep, facts, fx = _run(cap_usd=0.009)
    got = _verdicts(rep)
    check('cap for two reads: the first two in file order are read',
          (got['p-conn'], got['p-post'], got['p-comment']),
          ('strong', 'presence:budget_exceeded', 'presence:budget_exceeded'))


class _Failing(presence.FixtureApify):
    def __init__(self, cfg, fail: str) -> None:
        super().__init__(_FX, cfg)
        self._fail = fail

    def run_actor(self, actor, input, *, timeout_s=None):
        if self._fail in actor:
            self.calls.append((actor, input))
            return ApifyRun(actor=actor, status='FAILED', items=[], usd=0.0, error='boom')
        return super().run_actor(actor, input, timeout_s=timeout_s)


def test_actor_failures() -> None:
    cfg = load_config()
    code, rep, facts, _fx = _run(apify=_Failing(cfg, 'profile-scraper'))
    got = _verdicts(rep)
    check('profile run failed: no verdict, actor_failed',
          sorted(r for r, v in got.items() if v == 'presence:actor_failed'),
          ['p-comment', 'p-conn', 'p-left', 'p-missing', 'p-nopos', 'p-post', 'p-quiet', 'p-urn'])
    check('profile run failed: nothing guessed into the facts file',
          sorted(f['record_id'] for f in facts['facts']), ['p-cached'])
    code, rep, facts, _fx = _run(apify=_Failing(cfg, 'profile-posts'))
    got = _verdicts(rep)
    check('posts run failed: the under-500 people stop, the rest decide',
          (got['p-post'], got['p-quiet'], got['p-conn'], got['p-left']),
          ('presence:actor_failed', 'presence:actor_failed', 'strong', 'left'))
    check('still balanced', rep['balanced'], True)


def test_cli() -> None:
    tmp = tempfile.mkdtemp()
    saved = report_mod.RUNS_DIR
    report_mod.RUNS_DIR = tmp
    try:
        args = ['--needed', os.path.join(_FX, 'needed.json'), '--label', 'cli', '--fixtures', _FX,
                '--today', TODAY]
        check('CLI exit 0', presence.main(args), 0)
        out = os.path.join(tmp, 'finder', f'{TODAY}-cli-presence-facts.json')
        check('facts file written under runs', os.path.exists(out), True)
        check('one label, one run', presence.main(args), 2)
        check('a missing needed file is a usage error',
              presence.main(['--needed', os.path.join(tmp, 'nope.json'), '--label', 'x']), 2)
    finally:
        report_mod.RUNS_DIR = saved
        shutil.rmtree(tmp)


TESTS = (test_vocabulary, test_urls_and_urns, test_same_company, test_judge_profile,
         test_scraper_error_item, test_experience_fallback, test_case_kept_end_to_end,
         test_activity_window, test_fixture_run, test_budget, test_actor_failures, test_cli)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 — a crash is a failure, keep going
            import traceback
            FAILURES.append(f'{fn.__name__} raised {type(e).__name__}: {e}\n'
                            f'{traceback.format_exc()}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILED\n')
        for f in FAILURES:
            print(f'  - {f}\n')
        return 1
    print(f'all {len(TESTS)} presence tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
