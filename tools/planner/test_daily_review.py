"""
Tests for `daily_review.py`, the daily outbound review:

    python3 -m tools.planner.test_daily_review

Stdlib only, no network: vendors are a fake `http`, Slack a fake `opener`,
every run file is written into a tempdir. Same FAILURES-list style as
`test_summary.py`.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
from datetime import date, datetime, timezone

from . import daily_review as dr

FAILURES: list[str] = []
NOW = datetime(2026, 10, 9, 12, 0, tzinfo=timezone.utc)


def check(label: str, cond: bool) -> None:
    if not cond:
        FAILURES.append(label)


def _write(path: str, doc) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(doc, f) if not isinstance(doc, str) else f.write(doc)


def _call(vendor, status, verdict, detail=''):
    return {'vendor': vendor, 'http_status': status, 'verdict': verdict, 'detail': detail}


TRACKED = {  # a contact report since 1600692: per-row vendor_calls
    'started': '2026-10-09T08:00:00Z',
    'cost': {'by_kind': {'findymail_find': 0.0166, 'prospeo_find': 0.0, 'anymailfinder_find': 0.0,
                         'verify': 0.004}},
    'stages': [{'name': 'verify', 'arrived': 2, 'passed': 1}],
    'report': {'rows': [
        {'outcome': 'found_verified', 'reason': 'found', 'email_source': 'findymail',
         'vendor_calls': [_call('findymail', 200, 'found')]},
        {'outcome': 'not_found', 'reason': 'contact:not_found', 'email_source': None,
         'vendor_calls': [_call('findymail', 200, 'not_found'), _call('prospeo', 400, 'error', 'INTERNAL_ERROR'),
                          _call('anymailfinder', 402, 'refused', 'upgrade_needed'),
                          _call('anymailfinder', None, 'refused')]},
    ], 'vendor_http_status': {'findymail': {'200 found': 1}}},
}
UNTRACKED = {  # an older contact report: only email_source
    'started': '2026-10-05T08:00:00Z',
    'cost': {'by_kind': {'findymail_find': 0.0332, 'prospeo_find': 0.0166}},
    'stages': [{'name': 'verify', 'arrived': 3, 'passed': 3}],
    'report': {'rows': [
        {'outcome': 'found_verified', 'reason': 'found', 'email_source': 'findymail'},
        {'outcome': 'found_catch_all', 'reason': 'found', 'email_source': 'findymail'},
        {'outcome': 'found_verified', 'reason': 'found', 'email_source': 'prospeo'},
        {'outcome': 'found_verified', 'reason': 'found', 'email_source': 'convention'},
        {'outcome': 'not_found', 'reason': 'contact:not_found', 'email_source': None},
        {'outcome': 'not_found', 'reason': 'contact:budget_exceeded', 'email_source': None},
    ]},
}
OLD = dict(UNTRACKED, started='2026-09-20T08:00:00Z')
FIND = {'started': '2026-10-09T07:00:00Z', 'cost': {'apify_usd': 0.5, 'exa_usd': 0.02, 'llm_usd': 0.001,
                                                    'people': 12}}
HOOKS = {'started': '2026-10-08T20:00:00Z', 'cost': {'exa_searches': 10, 'exa_usd': 0.07}}
REPORTS = {'contact': [TRACKED, UNTRACKED, OLD], 'find': [FIND], 'hooks': [HOOKS]}


def test_vendor_usage_from_reports() -> None:
    week = dr.vendor_usage(REPORTS, since=datetime(2026, 10, 2, 12, tzinfo=timezone.utc))
    day = dr.vendor_usage(REPORTS, since=datetime(2026, 10, 8, 12, tzinfo=timezone.utc))
    fm, pr, am = day['findymail'], day['prospeo'], day['anymailfinder']
    check('24h findymail: 2 calls, 1 find, $0.0166', (fm['calls'], fm['finds'], fm['usd']) == (2, 1, 0.0166))
    check('24h prospeo: a 400 error is an error, never a miss', (pr['calls'], pr['errors'], pr['finds'])
          == (1, 1, 0) and pr['statuses'] == {'400 error': 1})
    check('24h anymailfinder: a 402 is a refusal; a not-sent pick is no call',
          (am['calls'], am['refusals']) == (1, 1) and am['statuses'] == {'402 refused': 1})
    check('the 09-20 report is outside the 7-day window', week['findymail']['finds'] == 3)
    check('an untracked report adds finds and $ but not calls',
          week['findymail']['calls'] == 2 and week['findymail']['tracked_finds'] == 1
          and week['findymail']['calls_partial'] and round(week['findymail']['usd'], 4) == 0.0498)
    check('untracked count reported', week['_untracked_contact_reports'] == 1
          and day['_untracked_contact_reports'] == 0)
    check('vulnv from the verify stage when no Apify run list', (week['vulnv']['calls'], week['vulnv']['finds'])
          == (5, 4) and week['vulnv']['usd'] == 0.004)
    check('Apify: people found, $ from reports, calls unknown without the run list',
          (day['apify']['finds'], day['apify']['usd'], day['apify']['calls_known']) == (12, 0.5, False))
    check('Apify: a find run with apify_usd > 0 is a paid finder run', day['apify']['paid_find_runs'] == 1)
    check('Exa: hooks searches + $ from hooks and find runs', (day['exa']['calls'], day['exa']['usd']) == (10, 0.09))
    check('OpenRouter: $ from llm_usd', day['openrouter']['usd'] == 0.001)


def test_vendor_usage_with_apify_runs() -> None:
    runs = [{'actId': 'V', 'startedAt': '2026-10-09T09:00:00Z', 'status': 'SUCCEEDED', 'usageTotalUsd': 0.03},
            {'actId': 'V', 'startedAt': '2026-10-09T09:05:00Z', 'status': 'FAILED', 'usageTotalUsd': 0.01},
            {'actId': 'H', 'startedAt': '2026-10-09T06:00:00Z', 'status': 'SUCCEEDED', 'usageTotalUsd': 0.4},
            {'actId': 'H', 'startedAt': '2026-10-01T06:00:00Z', 'status': 'SUCCEEDED', 'usageTotalUsd': 9.0}]
    u = dr.vendor_usage(REPORTS, since=datetime(2026, 10, 8, 12, tzinfo=timezone.utc), apify_runs=runs,
                        vulnv_actor_id='V')
    check('vulnv: calls are verified addresses, a FAILED run is an error, $ from the run list',
          (u['vulnv']['calls'], u['vulnv']['errors'], u['vulnv']['usd'], u['vulnv']['statuses'])
          == (2, 1, 0.04, {'FAILED': 1}))
    check('vulnv finds still from the verify stage', u['vulnv']['finds'] == 1)
    check('Apify: runs and $ inside the window only', (u['apify']['calls'], u['apify']['usd'],
                                                       u['apify']['calls_known']) == (1, 0.4, True))


def _usage(**over):
    base = {v: dr._blank_usage() for v in dr.VENDORS}
    for v, fields in over.items():
        base[v].update(fields)
    return base


def test_red_flags() -> None:
    watch = {'balance_floors': {'findymail': 500, 'apify_usd': 20, 'inboxkit_credits': 429},
             'bad_plans': {'prospeo': ['FREE']},
             'renewals': [{'vendor': 'inboxkit', 'date': '2026-10-17', 'what': 'mailboxes'},
                          {'vendor': 'smartlead', 'date': '2026-12-01'}]}
    usage = {'24h': _usage(anymailfinder={'calls': 40, 'finds': 0, 'tracked_finds': 0},
                           prospeo={'calls': 10, 'finds': 2, 'tracked_finds': 2, 'refusals': 3,
                                    'statuses': {'400 refused': 3}}),
             '7d': _usage(anymailfinder={'calls': 90, 'finds': 0, 'tracked_finds': 0},
                          findymail={'calls': 5, 'finds': 30, 'tracked_finds': 0, 'calls_partial': True})}
    balances = {'findymail': dr.parse_balance('findymail', 200, {'credits': 120}),
                'prospeo': dr.parse_balance('prospeo', 200, {'error': False, 'response': {
                    'current_plan': 'FREE', 'remaining_credits': 75, 'next_quota_renewal_date': '2026-11-08 09:57'}}),
                'apify': dr.parse_balance('apify', 200, {'data': {'limits': {'maxMonthlyUsageUsd': 199},
                                                                  'current': {'monthlyUsageUsd': 15.86}}}),
                'anymailfinder': dr.parse_balance('anymailfinder', 401, {'message': 'Invalid API key'}),
                'inboxkit': dr.parse_balance('inboxkit', 200, {'credits_remaining': 0, 'auto_topup_enabled': False})}
    flags = dr.red_flags(usage, balances, watch, date(2026, 10, 9))
    text = '\n'.join(flags)
    check('zero finds on 40 calls flags once, from the 24h window',
          sum('Anymailfinder: 40 calls and 0 finds in the last 24h' in f for f in flags) == 1
          and 'Anymailfinder: 90 calls' not in text)
    check('any refusal flags, with its status', 'Prospeo: 3 refusals in the last 24h (400 refused ×3)' in text)
    check('finds from older reports mean the vendor works: no zero-find flag',
          'Findymail: 5 calls' not in text)
    check('balance under floor', 'Findymail: balance 120 credits is under the 500 floor' in text)
    check('a failed balance read is a red flag', 'Anymailfinder: balance read failed (HTTP 401: Invalid API key)'
          in text)
    check('a lapsed plan is a red flag', 'Prospeo: on the FREE plan' in text)
    check('InboxKit wallet under its floor', 'InboxKit: balance 0 credits is under the 429 floor' in text)
    check('renewal within 10 days', 'InboxKit: renewal 2026-10-17 in 8 days (mailboxes)' in text)
    check('renewals further out are quiet', 'smartlead' not in text and '2026-11-08' not in text)
    check('a healthy Apify balance is quiet', 'Apify' not in text)
    check('vendor failures come before balances and renewals',
          flags.index(next(f for f in flags if 'refusals' in f)) < flags.index(
              next(f for f in flags if 'renewal' in f)))


def test_apify_zero_finds_like_with_like() -> None:
    """The 10-16 false alarm: batch.py check on a laptop not yet pulled saw
    cursor-oct15a's 102 Apify runs in the account-wide run list but none of
    its 100 finder reports (891 people), so '102 calls and 0 finds'. Calls
    and finds now come from the same finder reports; the run list only adds
    a note. The real alarm (finder runs paid Apify, found nobody) stays."""
    clock = datetime(2026, 10, 16, 9, 53, tzinfo=timezone.utc)
    runs = [{'actId': 'H', 'startedAt': f'2026-10-15T18:{m:02d}:00Z', 'status': 'SUCCEEDED',
             'usageTotalUsd': 0.05} for m in range(51)] + \
           [{'actId': 'H', 'startedAt': f'2026-10-15T19:{m:02d}:00Z', 'status': 'SUCCEEDED',
             'usageTotalUsd': 0.05} for m in range(51)]
    paid = {'started': '2026-10-15T18:50:42Z', 'cost': {'apify_usd': 0.075, 'exa_usd': 0.007, 'people': 16}}
    empty = dict(paid, cost={'apify_usd': 0.075, 'exa_usd': 0.007, 'people': 0})
    exa_only = dict(paid, cost={'apify_usd': 0.0, 'exa_usd': 0.007, 'people': 0})

    def usage(find, apify_runs):
        return {w: dr.vendor_usage({'contact': [], 'find': find, 'hooks': []}, since=clock - d,
                                   apify_runs=apify_runs, vulnv_actor_id='V') for w, d in dr.WINDOWS}

    def apify_flags(u):
        return [f for f in dr.red_flags(u, {}, {}, date(2026, 10, 16)) if f.startswith('Apify')]
    stale = usage([], runs)
    check('stale checkout: 102 runs, no finder report: no red flag',
          stale['24h']['apify']['calls'] == 102 and apify_flags(stale) == [])
    check('stale checkout: the note says why finds read 0',
          dr.apify_unreported_note(stale) == 'Apify: 102 runs in the last 24h and no finder report for them in '
          'this checkout, so finds read 0 here (git pull, then re-run; presence runs write none)')
    pulled = usage([paid] * 100, runs)
    check('pulled: 102 runs, 1,600 finds, no flag, no note', pulled['24h']['apify']['finds'] == 1600
          and apify_flags(pulled) == [] and dr.apify_unreported_note(pulled) is None)
    broken = usage([empty, empty], runs)
    check('real alarm: finder runs paid Apify and found nobody',
          apify_flags(broken) == ['Apify (LinkedIn pulls): 2 paid finder runs and 0 finds in the last 24h'])
    check('real alarm works without the run list too (offline, reports only)',
          apify_flags(usage([empty, empty], None)) == ['Apify (LinkedIn pulls): 2 paid finder runs and 0 finds '
                                                       'in the last 24h'])
    check('a find run that paid Apify nothing is no Apify call', apify_flags(usage([exa_only], runs)) == [])
    failed = usage([paid], [dict(runs[0], status='FAILED')])
    check('a FAILED run is still an error flag from the run list',
          apify_flags(failed) == ['Apify (LinkedIn pulls): 1 errors in the last 24h (FAILED ×1)'])
    root = _fixture_root()

    def http(method, url, headers, body=None):
        if 'actor-runs' in url:
            return 200, {'data': {'items': runs}}, None
        return _fake_http(method, url, headers, body)
    try:
        at = datetime(2026, 10, 16, 9, 53, 26, tzinfo=timezone.utc)
        rv = dr.build(date(2026, 10, 16), root=root, env={'APIFY_TOKEN': 'k'}, now=at, http=http, attio=None,
                      batch_verify=lambda days: [])
        check('build, stale: no Apify red flag, the note instead', not any(
            f.startswith('Apify') for f in rv['red_flags']) and any(
            n.startswith('Apify: 102 runs in the last 24h') for n in rv['vendor_notes']))
        _write(os.path.join(root, 'tools/finder/runs/2026-10-15-cursor-fx-b1-find-a-com.json'), paid)
        rv = dr.build(date(2026, 10, 16), root=root, env={'APIFY_TOKEN': 'k'}, now=at, http=http, attio=None,
                      batch_verify=lambda days: [])
        check('build, pulled: finds from the committed report, no flag, no note',
              rv['usage']['24h']['apify']['finds'] == 16 and not any(f.startswith('Apify') for f in rv['red_flags'])
              and not any(n.startswith('Apify: 102') for n in rv['vendor_notes']))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_parse_balance() -> None:
    p = dr.parse_balance
    check('findymail credits', p('findymail', 200, {'credits': 4458, 'verifier_credits': 5010})['value'] == 4458)
    pr = p('prospeo', 200, {'error': False, 'response': {'current_plan': 'STARTER', 'remaining_credits': 1980,
                                                         'next_quota_renewal_date': '2026-11-08 09:57:08+00:00'}})
    check('prospeo credits, plan and renewal', (pr['value'], pr['plan'], pr['renewal'])
          == (1980, 'STARTER', '2026-11-08'))
    check('anymailfinder credits_left', p('anymailfinder', 200, {'credits_left': 9974})['value'] == 9974)
    check('enrow credits', p('enrow', 200, {'credits': 999})['value'] == 999)
    ap = p('apify', 200, {'data': {'limits': {'maxMonthlyUsageUsd': 199}, 'current': {'monthlyUsageUsd': 15.86}}})
    check('apify: $ left of the monthly cap', (ap['value'], ap['unit']) == (183.14, 'usd'))
    check('openrouter: credits minus usage',
          p('openrouter', 200, {'data': {'total_credits': 10, 'total_usage': 3.2966}})['value'] == 6.70)
    ik = p('inboxkit', 200, {'credits_remaining': 0, 'auto_topup_enabled': False})
    check('inboxkit wallet', (ik['ok'], ik['value'], ik['detail']) == (True, 0, 'auto top-up off'))
    check('a shape change is a failed read, not a zero',
          p('findymail', 200, {'balance': 3})['ok'] is False)
    check('no answer at all', p('enrow', None, None, 'URLError: timed out')['detail'] == 'URLError: timed out')


def test_north_star() -> None:
    ns = {'target': 100, 'deadline': '2026-12-31', 'set_on': '2026-10-07', 'count_from': '2026-09-01'}
    convs = [{'person_id': 'a', 'date': '2026-10-07', 'icp': 'In ICP'},
             {'person_id': 'a', 'date': '2026-10-08', 'icp': 'In ICP'},       # same person twice
             {'person_id': 'b', 'date': '2026-09-08', 'icp': None},           # unclassified counts
             {'person_id': 'c', 'date': '2026-10-01', 'icp': 'Out - HOA'},    # not ICP
             {'person_id': 'd', 'date': '2026-07-02', 'icp': 'In ICP'},       # Solar era
             {'person_id': 'e', 'date': None, 'icp': 'In ICP'}]
    enrolled = ([{'person_id': f'p{i}', 'date': '2026-09-15', 'outcome': 'Active'} for i in range(100)]
                + [{'person_id': f'q{i}', 'date': '2026-10-08', 'outcome': 'Active'} for i in range(70)]
                + [{'person_id': f'n{i}', 'date': '2026-10-08', 'outcome': 'Never sent'} for i in range(30)])
    r = dr.north_star(convs, enrolled, date(2026, 10, 9), ns)
    check('2 conversations: distinct, ICP-eligible, since count_from', r['to_date'] == 2)
    check('1 on an unclassified account', r['unclassified'] == 1)
    check('both in the last 7 days? only a (10-07); b is 09-08', r['new_7d'] == 1)
    check('pace line: 2 days of 85 → 2.4', r['pace_line'] == 2.4)
    check('needed per day: 98 over 83 days', r['needed_per_day'] == round(98 / 83, 2))
    check('Never sent is not sequenced', r['sequenced_people'] == 170 and r['sequenced_per_day_7d'] == 10.0)
    check('needed sequenced/day = remaining / rate / days left',
          r['needed_sequenced_per_day'] == round(98 / (2 / 170) / 83, 1))
    zero = dr.north_star([], enrolled, date(2026, 10, 9), ns)
    check('no conversation yet: no needed sequencing pace', zero['needed_sequenced_per_day'] is None)


# ------------------------------------ canary exclusion (F22.11, sales hook x magnet)


class _FakeAttio:
    """Only `query`/`by_ids`, the two reads `attio_conversations` and
    `attio_enrolled` make."""

    def __init__(self, companies, people=(), enrollments=()):
        self._data = {'companies': list(companies), 'people': list(people),
                      'campaign_enrollments': list(enrollments)}

    def query(self, obj, filter=None, limit=500):
        return list(self._data.get(obj, []))

    def by_ids(self, obj, ids):
        wanted = {i for i in ids if i}
        return {r['id']['record_id']: r for r in self._data.get(obj, []) if r['id']['record_id'] in wanted}


def _co(rid, name, icp='In ICP'):
    return {'id': {'record_id': rid}, 'values': {'name': [{'value': name}],
                                                 'icp_status': [{'option': {'title': icp}}]}}


def _enr(rid, company, person, *, interest=None, outcome=None, replied=None):
    values = {'company': [{'target_record_id': company}], 'person': [{'target_record_id': person}]}
    if interest:
        values['interest_status'] = [{'option': {'title': interest}}]
    if outcome:
        values['outcome'] = [{'option': {'title': outcome}}]
    if replied:
        values['replied_date'] = [{'value': replied}]
    return {'id': {'record_id': rid}, 'values': values}


def test_attio_conversations_drops_the_canary_company() -> None:
    companies = [_co('c-real', 'Acme PM'), _co('c-canary', 'Nairon E2E Canary')]
    enrs = [_enr('e-real', 'c-real', 'p-real', interest='Interested', replied='2026-10-20'),
            _enr('e-canary', 'c-canary', 'p-canary', interest='Interested', replied='2026-10-21')]
    rows = dr.attio_conversations(_FakeAttio(companies, enrollments=enrs))
    check('only the real conversation is counted', {r['person_id'] for r in rows} == {'p-real'})


def test_attio_enrolled_drops_the_canary_company() -> None:
    companies = [_co('c-real', 'Acme PM'), _co('c-canary', 'Nairon E2E Canary')]
    enrs = [_enr('e-real', 'c-real', 'p-real', outcome='Active'),
            _enr('e-canary', 'c-canary', 'p-canary', outcome='Active')]
    for e, enrolled in zip(enrs, ('2026-10-20', '2026-10-20')):
        e['values']['enrolled_date'] = [{'value': enrolled}]
    rows = dr.attio_enrolled(_FakeAttio(companies, enrollments=enrs), '2026-10-01')
    check('only the real enrollment is counted', {r['person_id'] for r in rows} == {'p-real'})


def _p(level, state, channel=None, linkedin=False):
    return {'level': level, 'state': state, 'channel': channel, 'linkedin': linkedin}


STATS = {
    'g1': {'icp': 'In ICP', 'size': '11-50', 'people': [_p('L4', 'sequenced', 'Email'), _p('L1', 'not_looked_up'),
                                                        _p('L1', 'no_email', linkedin=True)]},
    'g2': {'icp': None, 'size': '51-250', 'people': [_p('L4', 'sequenced', 'LinkedIn'), _p('L3', 'ready'),
                                                     _p('L2', 'not_looked_up'), _p('L1', 'dead')]},
    'b1': {'icp': 'Out - Commercial', 'size': '11-50', 'people': [_p('L4', 'sequenced', 'Email')]},
    'b2': {'icp': 'Unreachable', 'size': '11-50', 'people': []},
    'e1': {'icp': 'In ICP', 'size': '11-50', 'people': []},
}


def test_batch_kpis() -> None:
    acc = dr.account_buckets(['g1', 'g2', 'b1', 'b2', 'e1', 'gone'], STATS)
    check('selected/missing/bad/empty/good', (acc['selected'], acc['missing'], acc['bad'], acc['empty'], acc['good'])
          == (6, 1, 2, 1, 2))
    pg = dr.per_good(acc['good_ids'], STATS, 0.5)
    check('found per good: 7 people / 2', pg['found'] == 3.5)
    check('sequenced per good and by channel', (pg['sequenced'], pg['seq_email'], pg['seq_linkedin'])
          == (1.0, 0.5, 0.5))
    check('contactable = sequenced 2 + ready 1 + 2 not looked up × 0.5 = 4 → 2.0 per good',
          pg['contactable'] == 2.0 and pg['expected'] == 0.5)
    check('no email but on LinkedIn', pg['no_email_linkedin'] == 0.5)
    check('found by level', pg['found_by_level'] == {'L4': 1.0, 'L3': 0.5, 'L2': 0.5, 'L1': 1.5})
    sizes = dr.by_size(acc['good_ids'], STATS, 0.5)
    check('by size band', sizes['11–50']['found'] == 3.0 and sizes['51–250']['found'] == 4.0)
    section = dr.batch_section([{'label': 'x', 'selected_ids': ['g1', 'g2', 'b1', 'b2', 'e1', 'gone'],
                                 'loop': True}], STATS, [UNTRACKED], 0.3, 0.5)
    check('section: $ per sequenced lead = 0.3 / 2', section['cost_per_sequenced_usd'] == 0.15)
    check('section: sequenced per batch', section['sequenced_per_batch'] == 2.0)


def test_rung_rates() -> None:
    r = dr.rung_rates([UNTRACKED])
    rungs = {x['rung']: x for x in r['rungs']}
    check('lookups that ran exclude a budget stop', r['lookups'] == 5)
    check('overall rate: 4 found of 5', r['rate'] == 0.8)
    check('convention first, then each vendor gets what the previous rung left',
          (rungs['convention']['reached'], rungs['findymail']['reached'], rungs['prospeo']['reached'],
           rungs['anymailfinder']['reached']) == (5, 4, 2, 1))
    check('rates per rung, estimated without telemetry',
          rungs['findymail']['rate'] == 0.5 and rungs['prospeo']['rate'] == 0.5
          and not rungs['findymail']['measured'])
    t = {x['rung']: x for x in dr.rung_rates([TRACKED])['rungs']}
    check('with telemetry a rung is reached by its own calls',
          (t['findymail']['reached'], t['prospeo']['reached'], t['anymailfinder']['reached']) == (2, 1, 1)
          and t['findymail']['measured'])


def test_bottleneck() -> None:
    base = {'good_share': 0.74, 'found_per_good': 5.6, 'email_find_rate': 0.51, 'contactable_per_good': 2.5,
            'sequenced_per_good': 1.04, 'cost_per_sequenced_usd': 0.07}
    b = dr.bottleneck({'good_share': 0.74, 'found_per_good': 4.2, 'email_find_rate': 0.6,
                       'contactable_per_good': 2.4, 'sequenced_per_good': 1.0, 'cost_per_sequenced_usd': 0.07}, base)
    check('found per good is the biggest gap (-25%)', b['stage'] == 'found per good account'
          and b['line'] == 'Bottleneck: found per good account at 4.20 vs baseline 5.60 (-25%)')
    c = dr.bottleneck({'cost_per_sequenced_usd': 0.14, 'found_per_good': 5.0}, base)
    check('cost counts the other way: doubling it is -50%', c['stage'] == 'variable cost per sequenced lead')
    ok = dr.bottleneck({'found_per_good': 6.0}, base)
    check('nothing below baseline', ok['stage'] is None and 'no stage is below' in ok['line'])


KPI_TEXT = ('# Outbound KPIs\n\nDefinitions:\n\n- **Selected**: ...\n\n'
            '## 2026-10-08 baseline (10 dispatched batches)\n\n| a | b |\n')


def test_kpi_block_insert() -> None:
    new, why = dr.insert_block(KPI_TEXT, '## 2026-10-09 daily review\n\nx\n', '2026-10-09')
    check('inserted above the newest dated block', why is None
          and new.index('## 2026-10-09 daily review') < new.index('## 2026-10-08 baseline')
          and new.startswith('# Outbound KPIs'))
    again, why2 = dr.insert_block(new, '## 2026-10-09 daily review\n', '2026-10-09')
    check('a second block for the same day is refused', again is None and 'already has' in why2)
    plain, _ = dr.insert_block('# KPIs\n', '## 2026-10-09 daily review\n', '2026-10-09')
    check('no dated block yet: appended', plain.endswith('## 2026-10-09 daily review\n'))
    root = tempfile.mkdtemp(prefix='dr-kpi-')
    try:
        path = os.path.join(root, 'k.md')
        _write(path, KPI_TEXT)
        err = dr.write_kpi_block(path, '## 2026-10-09 daily review\n\nx\n', '2026-10-09')
        with open(path, encoding='utf-8') as f:
            got = f.read()
        check('written atomically, old content kept', err is None and KPI_TEXT.split('## 2026')[0] in got
              and '## 2026-10-08 baseline' in got and '## 2026-10-09 daily review' in got)
        check('no temp file left behind', sorted(os.listdir(root)) == ['k.md'])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_open_tests() -> None:
    lines = dr.open_tests_lines([
        {'name': 'A', 'started': None, 'note': 'waits on X'},
        {'name': 'B', 'started': '2026-10-08', 'readout': '2026-10-15', 'metric': 'find rate'},
        {'name': 'C', 'started': '2026-10-01', 'readout': '2026-10-05'}], date(2026, 10, 9))
    check('not started', lines[0] == 'A: not started (waits on X)')
    check('readout in N days', lines[1] == 'B: started 2026-10-08, readout 2026-10-15 (in 6 days); metric: find rate')
    check('overdue', 'OVERDUE by 4 days' in lines[2])


def _fixture_root() -> str:
    root = tempfile.mkdtemp(prefix='dr-root-')
    label = 'loop-fx-b1'
    _write(os.path.join(root, dr.WATCHLIST_PATH), {
        'north_star': {'target': 100, 'deadline': '2026-12-31', 'set_on': '2026-10-07', 'count_from': '2026-09-01'},
        'balance_floors': {'findymail': 500}, 'renewals': [], 'open_tests': [],
        'baseline': {'batches': [], 'found_per_good': 5.6}, 'batches_before_loop': []})
    _write(os.path.join(root, dr.KPI_PATH), KPI_TEXT)
    _write(os.path.join(root, 'tools/finder/runs/2026-10-09-loop-fx-b1-c1-contact.json'), TRACKED)
    _write(os.path.join(root, f'tools/planner/runs/2026-10-08-{label}-final-plan.json'), {
        'cohort_ids': ['g1', 'b1'], 'accounts': [{'record_id': 'g1'}],
        'picks': [{'account_id': 'g1', 'campaign_row': 2, 'channel': 'Email', 'level': 'L4'}],
        'allocation': {'groups': [{'persona': 'C-suite', 'size': 1, 'rows': [
            {'row': 2, 'name': 'sales/Leasing/L4/C-suite/11-250/slow-listing', 'share': 100.0,
             'quota': 1, 'assigned': 1}]}], 'walk': {}}})
    _write(os.path.join(root, f'tools/ingest/runs/2026-10-09-{label}-dispatch.json'),
           {'applied': True, 'started': '2026-10-09T09:00:00Z', 'report': {'pushed': 1}})
    _write(os.path.join(root, f'tools/ingest/runs/2026-10-09-{label}-dispatch-dry.json'),
           {'applied': False, 'started': '2026-10-09T08:00:00Z', 'report': {'pushed': 0}})
    return root


def test_discover_and_tables() -> None:
    root = _fixture_root()
    try:
        batches = dr.discover_batches(root)
        check('one dispatched batch with its cohort', len(batches) == 1 and batches[0]['label'] == 'loop-fx-b1'
              and batches[0]['selected_ids'] == ['g1', 'b1'] and batches[0]['dispatched_on'] == '2026-10-09'
              and batches[0]['pushed'] == 1)
        plan = dr._read_json(os.path.join(root, 'tools/planner/runs/2026-10-08-loop-fx-b1-final-plan.json'))
        lines = dr.plan_tables([plan], [{'with_days': 1, 'no_days': 0, 'none': 0, 'not_researched': 1}])
        text = '\n'.join(lines)
        check('listing groups table', '1 · Listing with days' in text and 'Not researched' in text)
        check('plan line and share row', 'Plan: 1 people across 1 accounts' in text
              and 'C-suite sales · with days' in text)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _fake_http(method, url, headers, body=None):
    answers = {
        'findymail.com/api/credits': (200, {'credits': 100}),
        'account-information': (200, {'error': False, 'response': {'current_plan': 'STARTER',
                                                                   'remaining_credits': 1980}}),
        'v5.1/account': (200, {'credits_left': 9974}),
        'enrow.io/account/info': (200, {'credits': 999}),
        'users/me/limits': (200, {'data': {'limits': {'maxMonthlyUsageUsd': 199},
                                           'current': {'monthlyUsageUsd': 15}}}),
        'api/v1/credits': (200, {'data': {'total_credits': 10, 'total_usage': 3}}),
        'api/v1/key': (200, {'data': {'usage_daily': 0.8, 'usage_weekly': 0.9}}),
        'billing/wallet': (200, {'credits_remaining': 500, 'auto_topup_enabled': False}),
        'acts/vulnv': (200, {'data': {'id': 'V'}}),
        'actor-runs': (200, {'data': {'items': []}}),
    }
    for key, (status, doc) in answers.items():
        if key in url:
            return status, doc, None
    return 404, None, 'not found'


def test_run_offline_attio_and_slack() -> None:
    """The whole command with fake vendors and no Attio key: vendor health
    computes, the Attio sections say why they could not, Slack gets red
    flags first through the fake opener, and nothing is posted for real."""
    root = _fixture_root()
    sent: list = []

    def opener(request, timeout):
        sent.append(json.loads(request.data.decode()))
        return 200, b'{"ok": true}', {}
    try:
        code, res = dr.run(date(2026, 10, 9), root=root, write=True, slack=True, http=_fake_http,
                           opener=opener, now=NOW, env={'FINDYMAIL_API_KEY': 'k', 'PROSPEO_API_KEY': 'k',
                                                        'ANYMAILFINDER_API_KEY': 'k', 'ENROW_API_KEY': 'k',
                                                        'APIFY_TOKEN': 'k', 'OPENROUTER_API_KEY': 'k',
                                                        'INBOXKIT_API_KEY': 'k', 'SLACK_BOT_TOKEN': 'x',
                                                        'SLACK_ALERTS_CHANNEL': 'C1'})
        rv = res['review']
        check('exit 0', code == 0)
        check('findymail under its floor is the red flag; Prospeo error too',
              any('Findymail: balance 100 credits' in f for f in rv['red_flags'])
              and any('Prospeo: 1 errors in the last 24h' in f for f in rv['red_flags']))
        check('OpenRouter $ comes from the live key usage', '0.80' in '\n'.join(rv['vendor_table']))
        check('Attio sections explain themselves', 'attio' in rv['errors'] and rv['north_star'] is None)
        check('slack posted once, red flags first', len(sent) == 1
              and sent[0]['text'].split('\n')[1].startswith(':rotating_light:'))
        check('KPI block written newest first', res['kpi_written'])
        with open(os.path.join(root, dr.KPI_PATH), encoding='utf-8') as f:
            kpi = f.read()
        check('the block sits above the baseline', kpi.index('## 2026-10-09 daily review')
              < kpi.index('## 2026-10-08 baseline'))
        report = dr._read_json(res['path'])
        check('run report records the write and the covered batches', report['kpi_written'] is True
              and report['batches_covered'] == ['loop-fx-b1'] and report['slack']['ok'] is True)
        check('a later review starts from this one', dr.last_review(root, '2026-10-10')['review_date'] == '2026-10-09')
        code2, res2 = dr.run(date(2026, 10, 9), root=root, write=True, http=_fake_http, now=NOW, env={},
                             report=False)
        check('a second --write the same day is refused, exit 1', code2 == 1 and not res2['kpi_written'])
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_batches_tab_verify() -> None:
    """batch_log.verify over yesterday and today: a mismatch is one red flag,
    a failure to read the sheet is 'batches tab not verified', never a crash."""
    seen = []

    def mism(days):
        seen.append(days)
        return [{'kind': 'month_e', 'day': '2026-10-09', 'lane': 'Email:sales', 'cell': 'C5', 'sheet': 40,
                 'expected': 42, 'truth': 42, 'adjust': 0},
                {'kind': 'tab', 'day': '2026-10-09', 'lane': 'Email:sales', 'tab': 41, 'truth': 42}]

    def boom(days):
        raise RuntimeError('gsheets get failed')
    flags, err = dr.batches_tab_flags('.', date(2026, 10, 9), mism)
    check('verify asked for yesterday and today', seen == [[date(2026, 10, 8), date(2026, 10, 9)]])
    check('one red flag naming both mismatches', len(flags) == 1 and '2 mismatch(es)' in flags[0]
          and 'Email:sales E 40 (want 42)' in flags[0] and 'tab 41 vs Attio 42' in flags[0] and err is None)
    flags, err = dr.batches_tab_flags('.', date(2026, 10, 9), boom)
    check('a failure is reported, not raised', flags == [] and err.startswith('batches tab not verified')
          and 'gsheets get failed' in err)
    check('clean: nothing', dr.batches_tab_flags('.', date(2026, 10, 9), lambda days: []) == ([], None))
    unread = [{'kind': 'unread', 'what': 'Oct 2026', 'reason': 'helper missing'},
              {'kind': 'adjust_missing', 'day': '2026-10-09', 'lane': 'Email:content=-2', 'note': 'x', 'missing': 1}]
    flags, err = dr.batches_tab_flags('.', date(2026, 10, 9), lambda days: unread)
    check('an unread tab and a lost adjustment are red flags, in words',
          len(flags) == 1 and 'Oct 2026 not read: helper missing' in flags[0]
          and '2026-10-09 adjustment Email:content=-2 missing from the Batches tab' in flags[0])
    root = tempfile.mkdtemp()
    try:
        check('no batch_log.py under root: not verified', dr.batches_tab_flags(root, date(2026, 10, 9))
              == ([], 'batches tab not verified (no batch_log.py)'))
        rv = dr.build(date(2026, 10, 9), root=root, env={}, now=NOW, live=False, batch_verify=mism)
        check('build puts the flag in red_flags', any(f.startswith('Batches tab: 2 mismatch') for f in rv['red_flags']))
        rv = dr.build(date(2026, 10, 9), root=root, env={}, now=NOW, live=False, batch_verify=boom)
        check('build records the failure under errors', rv['errors'].get('batches_tab', '').startswith(
            'batches tab not verified'))
    finally:
        shutil.rmtree(root, ignore_errors=True)


def run_all() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith('test_') and callable(v)]
    for t in tests:
        try:
            t()
        except Exception as e:  # a crash is a failure, not the end of the run
            import traceback
            traceback.print_exc()
            FAILURES.append(f'{t.__name__} raised {type(e).__name__}: {e}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILURE(S):')
        for f in FAILURES:
            print(' -', f)
        return 1
    print(f'test_daily_review: {len(tests)} tests, all passed')
    return 0


if __name__ == '__main__':
    sys.exit(run_all())
