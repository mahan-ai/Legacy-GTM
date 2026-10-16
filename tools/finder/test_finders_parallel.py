"""
Tests for the email-lookup speed-up (2026-10-16, track T1 of
`context/research/parallelization-plan-2026-10-16.md`): lookups
`max_concurrent` at a time, a 429 never read as "out of credits", the
3-refusal stop under concurrency, Retry-After, the Prospeo numbers-only
LinkedIn id, the config knobs and the contact report's `throttled` block.
Offline: fake vendors with delays and 429 storms, never a real call.

    python3 -m tools.finder.test_finders_parallel
"""
from __future__ import annotations

import email.message
import io
import json
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from email.utils import formatdate

from . import http as http_mod
from .budget import Budget
from .config import load as load_config
from .finders import (Anymailfinder, Findymail, Icypeas, Prospeo, build_vendors, classify,
                      company_linkedin_for_prospeo, run_waterfall)
from .http import Response, retry_after_seconds, retry_delay, throttled, throttled_since
from .models import Account, Person
from .reasons import FLAGS, REASONS

from tools.ingest.ledger import Stage

FAILURES: list[str] = []
FM_URL = 'https://app.findymail.com/api/search/name'
AM_URL = 'https://api.anymailfinder.com/v5.1/find-email/person'
PR_URL = 'https://api.prospeo.io/bulk-enrich-person'
PARALLEL = {'max_concurrent': 8}


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def account(linkedin: str | None = None) -> Account:
    return Account(record_id='acct-1', name='Example Co', domain='example.com', linkedin=linkedin,
                   employee_range='11-50', sub_niche=[], sweep_state=None,
                   catch_all=None, email_convention=None)


def first_name(i: int) -> str:
    """Letters only (`split_name` strips digits): 0 -> 'paa', 27 -> 'pbb'."""
    return f'p{chr(97 + i // 26)}{chr(97 + i % 26)}'


def people(n: int, linkedin: str | None = None) -> list[Person]:
    acct = account(linkedin)
    return [Person(account=acct, first_name=first_name(i), last_name='Test', urn=f'u{i:02d}')
            for i in range(n)]


def index_of(body: dict) -> int:
    """The person a vendor call is about: 'pah Test' -> 7 (Findymail sends
    `name`, Anymailfinder `first_name`)."""
    first = (body.get('name') or body.get('first_name') or '').split()[0]
    return (ord(first[1]) - 97) * 26 + ord(first[2]) - 97


def found(i: int) -> Response:
    return Response(status=200, body={'contact': {'email': f'p{i:02d}@example.com'},
                                      'email': f'p{i:02d}@example.com', 'email_status': 'valid'},
                    text='')


MISS = Response(status=200, body={'contact': None}, text='')
REFUSED = Response(status=402, body={'error': 'Not enough credits'}, text='')
THROTTLED = Response(status=429, body={'message': 'Too Many Attempts.'}, text='')


class FakeVendor:
    """A thread-safe vendor stand-in: `answer(i)` per person, after
    `delay(i)` seconds; records every call and the most calls ever in
    flight at once."""

    def __init__(self, answer, delay=lambda i: 0.0):
        self.answer, self.delay = answer, delay
        self.lock = threading.Lock()
        self.calls: list[int] = []
        self.in_flight = 0
        self.max_in_flight = 0

    def __call__(self, url, headers, body):
        i = index_of(body)
        with self.lock:
            self.calls.append(i)
            self.in_flight += 1
            self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            time.sleep(self.delay(i))
            return self.answer(i)
        finally:
            with self.lock:
                self.in_flight -= 1


def verdicts(results) -> list[tuple]:
    return [(r.person_id, r.verdict, r.email, r.http_status) for r in results]


def run(cls, n, answer, *, delay=lambda i: 0.0, settings=None):
    """(results, the fake, on_found person ids, on_found threads)."""
    fake = FakeVendor(answer, delay)
    saved, threads = [], set()

    def on_found(find):
        saved.append(find.person_id)
        threads.add(threading.current_thread() is threading.main_thread())

    results = cls('key', transport=fake, settings=settings).find(people(n), on_found)
    return results, fake, saved, threads


def mixed(i: int) -> Response:
    return (found(i), MISS, THROTTLED)[i % 3]


# ---------------------------------------------------------------- concurrency


def test_same_results_same_order() -> None:
    """Later people answer first (the delay shrinks with the index): the
    results and the saves still come back in input order, identical to one
    lookup at a time."""
    slow_first = lambda i: (30 - i) * 0.002  # noqa: E731
    for cls in (Findymail, Anymailfinder):
        one, f1, saved1, _ = run(cls, 30, mixed, delay=slow_first)
        many, f8, saved8, threads = run(cls, 30, mixed, delay=slow_first, settings=PARALLEL)
        check(f'{cls.name}: 8 at a time = 1 at a time, in input order',
              verdicts(many), verdicts(one))
        check(f'{cls.name}: input order', [r.person_id for r in many],
              [p.ledger_id for p in people(30)])
        check(f'{cls.name}: saves in input order', saved8, saved1)
        check(f'{cls.name}: every save on the calling thread', threads, {True})
        check(f'{cls.name}: one at a time really is one at a time', f1.max_in_flight, 1)
        check(f'{cls.name}: lookups overlapped', f8.max_in_flight > 1, True)
        check(f'{cls.name}: everyone asked once', sorted(f8.calls), list(range(30)))


def test_never_more_than_8_in_flight() -> None:
    results, fake, _, _ = run(Findymail, 100, found, delay=lambda i: 0.003 + (i % 4) * 0.002,
                              settings=PARALLEL)
    check('100 lookups: never more than 8 in flight', fake.max_in_flight <= 8, True)
    check('100 lookups: the window was used', fake.max_in_flight > 1, True)
    check('100 lookups: all found', [r.verdict for r in results], ['found'] * 100)
    _, fake, _, _ = run(Findymail, 3, found, delay=lambda i: 0.01, settings={'max_concurrent': 64})
    check('a window wider than the list: one call per person', sorted(fake.calls), [0, 1, 2])


def test_refusal_stop_under_concurrency() -> None:
    """People 5, 6 and 7 are refused. One at a time: 8 calls, the rest never
    sent (today's behaviour). Eight at a time: the third refusal is handled
    with 8..14 already sent, so those are handled (their finds saved) and
    nothing after them is sent."""
    answer = lambda i: REFUSED if i in (5, 6, 7) else found(i)  # noqa: E731
    one, f1, saved1, _ = run(Findymail, 20, answer)
    check('1 at a time: 8 calls', f1.calls, list(range(8)))
    check('1 at a time: verdicts', [r.verdict for r in one],
          ['found'] * 5 + ['refused'] * 15)
    check('1 at a time: the 12 never sent say so',
          {r.detail for r in one[8:]}, {'not sent: the vendor refused 3 calls in a row'})
    many, f8, saved8, _ = run(Findymail, 20, answer, delay=lambda i: 0.002, settings=PARALLEL)
    check('8 at a time: no call after the stop', sorted(f8.calls), list(range(15)))
    check('8 at a time: verdicts', [r.verdict for r in many],
          ['found'] * 5 + ['refused'] * 3 + ['found'] * 7 + ['refused'] * 5)
    check('8 at a time: the refusals keep their answer',
          {r.http_status for r in many[5:8]}, {402})
    check('8 at a time: the 5 never sent have no status', {r.http_status for r in many[15:]},
          {None})
    check('8 at a time: finds already sent for are saved', len(saved8), 12)
    check('8 at a time: one verdict per person', len(many), 20)
    # the first 3 refused: refusals 1 and 2 each let one more call out (8,
    # 9), the third stops sending; the found answers after it never restart it
    answer = lambda i: REFUSED if i < 3 else found(i)  # noqa: E731
    many, f8, _, _ = run(Anymailfinder, 30, answer, delay=lambda i: 0.002, settings=PARALLEL)
    check('stop at the first 3: 8 + 2 sent, never more', sorted(f8.calls), list(range(10)))
    check('stop at the first 3: verdicts', [r.verdict for r in many],
          ['refused'] * 3 + ['found'] * 7 + ['refused'] * 20)


def test_429_never_trips_the_stop() -> None:
    for settings in (None, PARALLEL):
        results, fake, _, _ = run(Findymail, 12, lambda i: THROTTLED, settings=settings)
        width = (settings or {}).get('max_concurrent', 1)
        check(f'{width} at a time, all throttled: every person still asked',
              sorted(fake.calls), list(range(12)))
        check(f'{width} at a time, all throttled: errors, never refusals',
              {(r.verdict, r.http_status) for r in results}, {('error', 429)})
    check('classify: a 429 is an error', classify(THROTTLED)[0], 'error')
    check('classify: a 402 is still a refusal', classify(REFUSED)[0], 'refused')
    check('classify: a 200 "Not enough credits" is still a refusal',
          classify(Response(200, {'error': 'Not enough credits'}, ''))[0], 'refused')
    check('classify: rate-limit text is a throttle, not a refusal',
          classify(Response(400, {'error': True, 'error_code': 'RATE_LIMITED'}, ''))[0], 'error')
    check('classify: a 402 naming a rate limit is still a refusal',
          classify(Response(402, {'message': 'rate limit: buy credits'}, ''))[0], 'refused')
    check('classify: a monthly limit is a refusal',
          classify(Response(400, {'message': 'Monthly limit reached'}, ''))[0], 'refused')


def test_waterfall_moves_a_throttled_person_on() -> None:
    """Findymail answers 429 for everyone: each person goes on to
    Anymailfinder and is found there, flagged vendor_error, never
    credits_exhausted."""
    stage = Stage('finders', REASONS['finders'], FLAGS['finders'])
    budget = Budget(cap_usd=100.0, unit_cost={'findymail_find': 0.02, 'anymailfinder_find': 0.02})
    fm = Findymail('k', transport=FakeVendor(lambda i: THROTTLED), settings=PARALLEL)
    am = Anymailfinder('k', transport=FakeVendor(found), settings=PARALLEL)
    who = people(10)
    got, missed = run_waterfall(who, stage, vendors=[fm, am], on_found=lambda f: None,
                                budget=budget, config={'finder_order': ['findymail', 'anymailfinder']})
    report = stage.to_dict()
    check('throttled at rung 1: all found at rung 2', ([p.email_source for p in got], missed),
          (['anymailfinder'] * 10, []))
    check('throttled at rung 1: vendor_error flags, no credits_exhausted',
          sorted({f['reason'] for f in report['flags']}), ['finder:vendor_error'])
    check('throttled at rung 1: only Anymailfinder charged',
          (budget.by_kind.get('findymail_find', 0), round(budget.by_kind['anymailfinder_find'], 4)),
          (0, 0.2))


def test_adapter_bug_under_concurrency() -> None:
    def answer(i):
        if i == 4:
            raise RuntimeError('adapter bug')
        return found(i)
    results, _, saved, _ = run(Findymail, 10, answer, settings=PARALLEL)
    check('one call raising: that person is an error, the run goes on',
          [r.verdict for r in results], ['found'] * 4 + ['error'] + ['found'] * 5)
    check('one call raising: the detail names it', results[4].detail, 'adapter bug')
    check('one call raising: the other 9 saved', len(saved), 9)


# ------------------------------------------------------------- http.py retries


class FakeUrlopen:
    """Stands in for `urllib.request.urlopen`: `plan(i, attempt)` returns a
    status (and Retry-After) per call, by the person's index."""

    def __init__(self, plan, delay=0.0):
        self.plan, self.delay = plan, delay
        self.lock = threading.Lock()
        self.attempts: dict[int, int] = {}

    def __call__(self, request, timeout=None):
        i = index_of(json.loads(request.data))
        with self.lock:
            attempt = self.attempts.get(i, 0)
            self.attempts[i] = attempt + 1
        time.sleep(self.delay)
        status, retry_after = self.plan(i, attempt)
        if status == 200:
            return _Answer(f'{{"contact": {{"email": "p{i:02d}@example.com"}}}}')
        headers = email.message.Message()
        if retry_after is not None:
            headers['Retry-After'] = retry_after
        raise urllib.error.HTTPError(request.full_url, status, 'x', headers,
                                     io.BytesIO(b'{"message": "Too Many Attempts."}'))


class _Answer:
    status = 200

    def __init__(self, text):
        self.text = text
        self.headers = email.message.Message()
        self.headers['X-Ratelimit-Remaining'] = '4999'

    def read(self):
        return self.text.encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def with_fake_network(urlopen, fn):
    sleeps: list[float] = []
    lock = threading.Lock()

    def fake_sleep(s):
        with lock:
            sleeps.append(s)

    real_open, real_sleep = urllib.request.urlopen, http_mod._sleep
    urllib.request.urlopen, http_mod._sleep = urlopen, fake_sleep
    try:
        return fn(), sleeps
    finally:
        urllib.request.urlopen, http_mod._sleep = real_open, real_sleep


def test_429_storm_through_the_transport() -> None:
    """16 people, 8 at a time, every one throttled twice then answered: all
    found, in order, and the 32 recovered 429s are counted for Findymail."""
    before = throttled()
    fake = FakeUrlopen(lambda i, attempt: (429, None) if attempt < 2 else (200, None), delay=0.002)
    vendor = Findymail('k', settings=PARALLEL)  # the real urllib_transport
    results, sleeps = with_fake_network(fake, lambda: vendor.find(people(16), lambda f: None))
    check('429 storm: all found, in input order',
          [(r.person_id, r.verdict) for r in results],
          [(p.ledger_id, 'found') for p in people(16)])
    check('429 storm: counted as recovered throttles', throttled_since(before), {'findymail': 32})
    check('429 storm: two backoffs per person', len(sleeps), 32)


def test_transport_retry_shape() -> None:
    before = throttled()
    fake = FakeUrlopen(lambda i, attempt: (429, None))
    response, sleeps = with_fake_network(
        fake, lambda: http_mod.urllib_transport(FM_URL, {}, {'name': 'paa Test'}))
    check('still throttled after 4 retries: a final 429', (response.status, response.throttled),
          (429, 4))
    check('4 retries, 5 calls', fake.attempts, {0: 5})
    for n, (low, high) in enumerate(((0.5, 0.75), (1, 1.5), (2, 3), (4, 6))):
        check(f'retry {n + 1}: {low}-{high} s with jitter', low <= sleeps[n] <= high, True)
    check('a final 429 is not a recovered throttle', throttled_since(before), {})

    fake = FakeUrlopen(lambda i, attempt: (429, '7') if attempt == 0 else (200, None))
    response, sleeps = with_fake_network(
        fake, lambda: http_mod.urllib_transport(FM_URL, {}, {'name': 'paa Test'}))
    check('Retry-After 7 s honoured', sleeps, [7.0])
    check('the answer carries its headers and its throttle count',
          (response.status, response.headers.get('x-ratelimit-remaining'), response.throttled),
          (200, '4999', 1))
    fake = FakeUrlopen(lambda i, attempt: (429, '120') if attempt == 0 else (200, None))
    _, sleeps = with_fake_network(
        fake, lambda: http_mod.urllib_transport(FM_URL, {}, {'name': 'paa Test'}))
    check('Retry-After capped at 30 s', sleeps, [30.0])
    when = formatdate(time.time() + 12, usegmt=True)
    fake = FakeUrlopen(lambda i, attempt: (503, when) if attempt == 0 else (200, None))
    _, sleeps = with_fake_network(
        fake, lambda: http_mod.urllib_transport(FM_URL, {}, {'name': 'paa Test'}))
    check('Retry-After as an HTTP date, on a 503 too', 10 <= sleeps[0] <= 12.5, True)


def test_retry_after_parsing() -> None:
    now = 1_800_000_000.0
    check('seconds', retry_after_seconds('3'), 3.0)
    check('decimal seconds', retry_after_seconds(' 1.5 '), 1.5)
    check('HTTP date', retry_after_seconds(formatdate(now + 20, usegmt=True), now=now), 20.0)
    check('a date in the past is 0', retry_after_seconds(formatdate(now - 5, usegmt=True), now=now),
          0.0)
    check('negative seconds are 0', retry_after_seconds('-4'), 0.0)
    for value in (None, '', 'soon', 'Mon, 99 Foo'):
        check(f'unreadable {value!r}', retry_after_seconds(value), None)
    check('no Retry-After: plain backoff', 0.5 <= retry_delay(0) <= 0.75, True)
    check('a short Retry-After never shortens the backoff', 4 <= retry_delay(3, '1') <= 6, True)
    check('host names', [http_mod.vendor_of(u) for u in (FM_URL, AM_URL, PR_URL,
                                                          'https://api.enrow.io/x')],
          ['findymail', 'anymailfinder', 'prospeo', 'enrow'])


# ------------------------------------------------------------------ Prospeo


def test_prospeo_numbers_only_linkedin_dropped() -> None:
    check('a name slug is sent', company_linkedin_for_prospeo(
        'https://www.linkedin.com/company/denizen-management'),
        'https://www.linkedin.com/company/denizen-management')
    check('a slug starting with digits is still a name', company_linkedin_for_prospeo(
        'https://www.linkedin.com/company/1st-choice-pm/'), 'https://www.linkedin.com/company/1st-choice-pm/')
    for url in ('https://www.linkedin.com/company/83172963', 'linkedin.com/company/83172963/',
                'https://www.linkedin.com/company/83172963?trk=x', '', None,
                'https://example.com/about'):
        check(f'never sent: {url!r}', company_linkedin_for_prospeo(url), None)
    sent: list[dict] = []

    def transport(url, headers, body):
        sent.append(body)
        return Response(200, {'error': False, 'matched': [], 'not_matched': [
            r['identifier'] for r in body['data']]}, '')

    for linkedin, want in (('https://www.linkedin.com/company/83172963', None),
                           ('https://www.linkedin.com/company/denizen-management',
                            'https://www.linkedin.com/company/denizen-management'),
                           (None, None)):
        sent.clear()
        results = Prospeo('k', transport=transport).find(people(2, linkedin), lambda f: None)
        check(f'prospeo record for {linkedin!r}',
              {r.get('company_linkedin_url') for r in sent[0]['data']}, {want})
        check(f'prospeo {linkedin!r}: still looked up', [r.verdict for r in results],
              ['not_found'] * 2)


def test_prospeo_429_waits_once_for_the_minute() -> None:
    def vendor(answers):
        calls: list[int] = []

        def transport(url, headers, body):
            calls.append(1)
            return answers[min(len(calls), len(answers)) - 1]
        v = Prospeo('k', transport=transport)
        waits: list[float] = []
        v.sleep = waits.append
        return v, calls, waits

    ok = Response(200, {'error': False, 'matched': [], 'not_matched': [p.ledger_id for p in people(2)]}, '')
    for retry_after, want in (('7', [7.0]), (None, [60.0]), ('300', [60.0])):
        throttle = Response(429, {'error': True, 'error_code': 'RATE_LIMITED'}, '',
                            headers={'retry-after': retry_after} if retry_after else {})
        v, calls, waits = vendor([throttle, ok])
        results = v.find(people(2), lambda f: None)
        check(f'prospeo 429 (Retry-After {retry_after}): waited', waits, want)
        check(f'prospeo 429 (Retry-After {retry_after}): sent again once, answered',
              (len(calls), [r.verdict for r in results]), (2, ['not_found'] * 2))
    v, calls, waits = vendor([THROTTLED, THROTTLED, ok])
    results = v.find(people(2), lambda f: None)
    check('prospeo 429 twice: an error, not a refusal, after one wait',
          (len(calls), waits, {(r.verdict, r.http_status) for r in results}),
          (2, [60.0], {('error', 429)}))
    fm = Findymail('k', transport=FakeVendor(lambda i: THROTTLED))
    waits = []
    fm.sleep = waits.append
    fm.find(people(1), lambda f: None)
    check('findymail 429: no minute wait (http.py already retried it)', waits, [])


# ------------------------------------------------------------------- config


def test_config_knobs() -> None:
    cfg = load_config()
    check('finder_order: icypeas and enrow dropped', cfg['finder_order'],
          ['findymail', 'prospeo', 'anymailfinder'])
    check('8 at a time for findymail and anymailfinder',
          (cfg['findymail'], cfg['anymailfinder']), ({'max_concurrent': 8}, {'max_concurrent': 8}))
    check('ICP check 32 at once', cfg['icp']['max_concurrent'], 32)
    check('icypeas/enrow kept for the restore', (cfg['icypeas'], cfg['enrow']),
          ({'poll_interval_s': 3, 'poll_timeout_s': 60}, {'poll_interval_s': 3, 'poll_timeout_s': 60}))
    env = {'FINDYMAIL_API_KEY': 'a', 'PROSPEO_API_KEY': 'b', 'ANYMAILFINDER_API_KEY': 'c',
           'ICYPEAS_API_KEY': 'd', 'ENROW_API_KEY': 'e'}
    check('built: findymail 8, prospeo 1, anymailfinder 8',
          [(v.name, v.max_concurrent) for v in build_vendors(cfg, env)],
          [('findymail', 8), ('prospeo', 1), ('anymailfinder', 8)])
    restored = {**cfg, 'finder_order': cfg['finder_order'] + ['icypeas', 'enrow'],
                'icypeas': {**cfg['icypeas'], 'max_concurrent': 8}}
    check('restored: five rungs; a polled search stays one at a time',
          [(v.name, v.max_concurrent) for v in build_vendors(restored, env)],
          [('findymail', 8), ('prospeo', 1), ('anymailfinder', 8), ('icypeas', 1), ('enrow', 1)])
    for value, want in (({'max_concurrent': 1}, 1), ({'max_concurrent': 0}, 1),
                        ({'max_concurrent': 'x'}, 1), ({}, 1), (None, 1)):
        check(f'max_concurrent {value!r}', Findymail('k', settings=value).max_concurrent, want)
    check('Icypeas ignores max_concurrent', Icypeas('k', settings=PARALLEL).max_concurrent, 1)


def test_off_switch_is_todays_order() -> None:
    """`max_concurrent: 1`: request, save, request, save, exactly as before."""
    events: list[tuple] = []

    def transport(url, headers, body):
        events.append(('request', index_of(body)))
        return found(index_of(body))

    Findymail('k', transport=transport, settings={'max_concurrent': 1}).find(
        people(3), lambda f: events.append(('save', f.person_id[-3:])))
    check('off switch: one request, one save, in turn', events, [
        ('request', 0), ('save', 'u00'), ('request', 1), ('save', 'u01'),
        ('request', 2), ('save', 'u02')])


# ------------------------------------------------------- the contact report


def test_contact_report_has_throttled() -> None:
    from . import test_contact as tc
    from .contact import run_contact

    with tempfile.TemporaryDirectory() as d:
        fakes, _ = tc._fakes(dry_run=True)
        _, report = run_contact(picks=tc.FIXTURE_PICKS['picks'], apply=False, label='t',
                                today=tc.TODAY, runs_directory=d, **fakes)
        check('contact report: throttled is {} when nothing was throttled',
              report['report'].get('throttled'), {})
        fakes, sent = tc._fakes(dry_run=True)
        inner = fakes['transport']

        def throttled_once(url, headers, body):
            # a lookup that was throttled once, then answered (what
            # urllib_transport records)
            return http_mod._answer(url, 1, inner(url, headers, body))

        fakes['transport'] = throttled_once
        _, report = run_contact(picks=tc.FIXTURE_PICKS['picks'], apply=False, label='t2',
                                today=tc.TODAY, runs_directory=d, **fakes)
        calls = {}
        for url, _ in sent:
            calls[http_mod.vendor_of(url)] = calls.get(http_mod.vendor_of(url), 0) + 1
        check('contact report: one recovered 429 per vendor call', report['report']['throttled'],
              calls)
        check('contact report: some vendor was asked', bool(calls), True)


TESTS = (
    test_same_results_same_order,
    test_never_more_than_8_in_flight,
    test_refusal_stop_under_concurrency,
    test_429_never_trips_the_stop,
    test_waterfall_moves_a_throttled_person_on,
    test_adapter_bug_under_concurrency,
    test_429_storm_through_the_transport,
    test_transport_retry_shape,
    test_retry_after_parsing,
    test_prospeo_numbers_only_linkedin_dropped,
    test_prospeo_429_waits_once_for_the_minute,
    test_config_knobs,
    test_off_switch_is_todays_order,
    test_contact_report_has_throttled,
)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as e:  # noqa: BLE001 — a crash is a failure, keep going
            import traceback
            traceback.print_exc()
            FAILURES.append(f'{fn.__name__} raised {type(e).__name__}: {e}')
    if FAILURES:
        print(f'{len(FAILURES)} FAILED\n')
        for f in FAILURES:
            print(f'  - {f}\n')
        return 1
    print(f'all {len(TESTS)} parallel finder tests passed')
    return 0


if __name__ == '__main__':
    sys.exit(main())
