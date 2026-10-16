"""
Tests for station 4 — the three pay-on-found finder adapters and the
waterfall. No network, no dependency outside the standard library and the
ledger law:

    python3 -m tools.finder.test_finders

Every `Transport` here is a `FixtureTransport`: it replays a queue of
recorded fixture bodies (`fixtures/*.json`) per URL, in the order queued,
and records every call so ordering (save-as-you-go) can be asserted
directly rather than inferred.
"""
from __future__ import annotations

import json
import os
import sys

from .budget import Budget
from .config import load as load_config
from .finders import (
    CREDIT_STATUSES, Anymailfinder, Enrow, Findymail, Icypeas, Prospeo, build_vendors,
    classify, run_waterfall,
)
from .http import Response
from .models import Account, Person
from .reasons import FLAGS, REASONS

from tools.ingest.ledger import LedgerError, Stage

FAILURES: list[str] = []
FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# --------------------------------------------------------------- fixtures


def load_fixture(name: str) -> Response:
    with open(os.path.join(FIXTURES_DIR, f'{name}.json')) as f:
        data = json.load(f)
    body = data.get('body')
    text = data.get('text', json.dumps(body) if body is not None else '')
    return Response(status=data['status'], body=body, text=text)


class FixtureTransport:
    """A `Transport` that replays a per-URL queue of named fixtures, in
    order (the last one repeats once a queue is exhausted). Every call is
    recorded as `(url, body)` in `self.calls`."""

    def __init__(self, by_url: dict[str, list[str]]):
        self._queues = {url: list(names) for url, names in by_url.items()}
        self._index = {url: 0 for url in by_url}
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url: str, headers: dict, body: dict) -> Response:
        self.calls.append((url, body))
        queue = self._queues.get(url)
        if not queue:
            raise AssertionError(f'no fixtures queued for {url}')
        i = self._index[url]
        name = queue[min(i, len(queue) - 1)]
        self._index[url] = i + 1
        return load_fixture(name)


def no_cap_budget() -> Budget:
    return Budget(cap_usd=100.0, unit_cost={
        'findymail_find': 0.02, 'prospeo_find': 0.02, 'anymailfinder_find': 0.07,
    })


def make_account(domain: str = 'example.com', linkedin: str | None = None) -> Account:
    return Account(record_id='acct-1', name='Example Co', domain=domain, linkedin=linkedin,
                   employee_range='11-50', sub_niche=[], sweep_state=None,
                   catch_all=None, email_convention=None)


def make_person(urn: str, first: str = 'Jane', last: str = 'Doe', *,
                account: Account | None = None) -> Person:
    return Person(account=account or make_account(), first_name=first, last_name=last, urn=urn)


def new_stage() -> Stage:
    return Stage('finders', REASONS['finders'], FLAGS['finders'])


def balanced(stage: Stage) -> bool:
    try:
        stage.balance()
        return True
    except LedgerError:
        return False


# --------------------------------------------------------------- constants


def test_credit_statuses() -> None:
    # 429 left on 2026-10-16: a rate limit is an error, never a refusal
    check('CREDIT_STATUSES matches the wire contract', CREDIT_STATUSES, (402, 423))


# ------------------------------------------------------------- findymail


def test_findymail_found() -> None:
    url = 'https://app.findymail.com/api/search/name'
    transport = FixtureTransport({url: ['findymail_found']})
    vendor = Findymail('key', transport=transport)
    p = make_person('u1')
    on_found_calls = []
    results = vendor.find([p], on_found_calls.append)
    check('findymail found: one result', len(results), 1)
    check('findymail found: verdict', results[0].verdict, 'found')
    check('findymail found: email parsed', results[0].email, 'jane.doe@example.com')
    check('findymail found: on-domain', results[0].off_domain, False)
    check('findymail found: on_found called with the same object', on_found_calls, results)


def test_findymail_not_found() -> None:
    url = 'https://app.findymail.com/api/search/name'
    transport = FixtureTransport({url: ['findymail_not_found']})
    vendor = Findymail('key', transport=transport)
    results = vendor.find([make_person('u1')], lambda f: None)
    check('findymail not_found: verdict', results[0].verdict, 'not_found')
    check('findymail not_found: no email', results[0].email, None)


def test_bare_403_is_an_error_not_a_credit_refusal() -> None:
    # Cloudflare's "error code: 1010" 403 on a Python-urllib User-Agent
    # (2026-09-15) had been read as credits_exhausted on every Findymail call.
    def transport(url, headers, body):
        return Response(status=403, body=None, text='error code: 1010')
    finder = Findymail('key', transport=transport)
    results = finder.find([make_person('u1', first='Dana', last='Bates')], lambda f: None)
    check('bare 403: verdict is error, not refused', results[0].verdict, 'error')
    check('bare 403: detail names the status and the body', results[0].detail.startswith('http_403: error code: 1010'), True)


def test_transport_default_headers_name_a_real_client() -> None:
    from .http import default_headers, USER_AGENT
    headers = default_headers({'Authorization': 'Bearer x'})
    check('User-Agent is ours, not Python-urllib', headers['User-Agent'], USER_AGENT)
    check('Accept is JSON', headers['Accept'], 'application/json')
    check('caller headers survive', headers['Authorization'], 'Bearer x')


def test_findymail_success_body_containing_credit_word_is_not_a_refusal() -> None:
    # A paid find at a domain that happens to contain 'limit' (Limitless
    # Property Management, Unlimited Realty, ... common in PM company
    # names) must never be misread as a credit refusal just because the
    # word appears somewhere in the echoed success body.
    def transport(url, headers, body):
        return Response(status=200, body={
            'contact': {'name': 'Jane Doe', 'domain': 'limitlesspm.com',
                        'email': 'jane@limitlesspm.com'}}, text='')

    vendor = Findymail('key', transport=transport)
    results = vendor.find([make_person('u1')], lambda f: None)
    check('credit word in success body: verdict is found, not refused',
          results[0].verdict, 'found')
    check('credit word in success body: email carried through',
          results[0].email, 'jane@limitlesspm.com')


def test_findymail_name_built_from_split_parts() -> None:
    url = 'https://app.findymail.com/api/search/name'
    transport = FixtureTransport({url: ['findymail_found']})
    vendor = Findymail('key', transport=transport)
    p = make_person('u1', first='Jane', last='Doe, CPM')
    vendor.find([p], lambda f: None)
    sent_body = transport.calls[0][1]
    check('findymail: name built as "first last", credentials stripped',
          sent_body['name'], 'Jane Doe')
    check('findymail: domain passed through', sent_body['domain'], 'example.com')


# --------------------------------------------------------------- prospeo


def test_prospeo_batch_split_and_identifier_roundtrip() -> None:
    url = 'https://api.prospeo.io/bulk-enrich-person'
    transport = FixtureTransport({url: ['prospeo_bulk', 'prospeo_bulk']})
    vendor = Prospeo('key', transport=transport)
    account = make_account()
    people = [make_person(f'u{i}', account=account) for i in range(1, 55)]
    on_found_calls = []
    results = vendor.find(people, on_found_calls.append)

    check('prospeo: 54 people split into two calls (50 + 4)', len(transport.calls), 2)
    check('prospeo: first call carries 50 records',
          len(transport.calls[0][1]['data']), 50)
    check('prospeo: second call carries the remaining 4',
          len(transport.calls[1][1]['data']), 4)
    check('prospeo: only_verified_email always true',
          all(call[1]['only_verified_email'] is True for call in transport.calls), True)
    check('prospeo: never sends company_name',
          all('company_name' not in rec for call in transport.calls for rec in call[1]['data']), True)

    check('prospeo: every person gets exactly one verdict', len(results), 54)
    by_id = {r.person_id: r for r in results}
    u1 = 'person:example.com:u1'
    u2 = 'person:example.com:u2'
    u3 = 'person:example.com:u3'
    u4 = 'person:example.com:u4'
    check('prospeo: matched + on-domain -> found', by_id[u1].verdict, 'found')
    check('prospeo: matched + on-domain -> not off_domain', by_id[u1].off_domain, False)
    check('prospeo: matched + alternate domain -> found, flagged off-domain',
          (by_id[u2].verdict, by_id[u2].off_domain), ('found', True))
    check('prospeo: in not_matched -> not_found', by_id[u3].verdict, 'not_found')
    check('prospeo: matched but not VERIFIED+revealed -> not_found', by_id[u4].verdict, 'not_found')
    check('prospeo: a filler identifier absent from the response body still gets a verdict, '
          'an error (never answered), not a miss',
          (by_id['person:example.com:u25'].verdict, by_id['person:example.com:u25'].detail),
          ('error', 'http_200: missing from the response'))
    check('prospeo: on_found fired only for the two real finds', len(on_found_calls), 2)

    u1_person = next(p for p in people if p.ledger_id == u1)
    check('prospeo: free linkedin backfill applied on a found row',
          u1_person.linkedin, 'https://www.linkedin.com/in/johnsmith')


def test_prospeo_company_linkedin_url_included_when_known() -> None:
    url = 'https://api.prospeo.io/bulk-enrich-person'
    transport = FixtureTransport({url: ['prospeo_bulk']})
    vendor = Prospeo('key', transport=transport)
    account = make_account(linkedin='https://www.linkedin.com/company/example')
    vendor.find([make_person('u1', account=account)], lambda f: None)
    sent_record = transport.calls[0][1]['data'][0]
    check('prospeo: company_linkedin_url sent when the account has one',
          sent_record['company_linkedin_url'], 'https://www.linkedin.com/company/example')


def test_prospeo_omits_company_linkedin_url_when_unknown() -> None:
    url = 'https://api.prospeo.io/bulk-enrich-person'
    transport = FixtureTransport({url: ['prospeo_bulk']})
    vendor = Prospeo('key', transport=transport)
    vendor.find([make_person('u1')], lambda f: None)  # default account has no linkedin
    sent_record = transport.calls[0][1]['data'][0]
    check('prospeo: company_linkedin_url omitted, not sent as null/empty',
          'company_linkedin_url' in sent_record, False)


# ----------------------------------------------------------- anymailfinder


def test_anymailfinder_found() -> None:
    url = 'https://api.anymailfinder.com/v5.1/find-email/person'
    transport = FixtureTransport({url: ['anymailfinder_found']})
    vendor = Anymailfinder('key', transport=transport)
    results = vendor.find([make_person('u1')], lambda f: None)
    check('anymailfinder found: verdict', results[0].verdict, 'found')
    check('anymailfinder found: email', results[0].email, 'mark.evans@example.com')
    check('anymailfinder: no Bearer prefix on Authorization',
          transport.calls[0][1] and 'first_name' in transport.calls[0][1], True)


def test_anymailfinder_auth_header_has_no_bearer_prefix() -> None:
    seen_headers = {}

    def transport(url, headers, body):
        seen_headers.update(headers)
        return load_fixture('anymailfinder_found')

    vendor = Anymailfinder('raw-key-123', transport=transport)
    vendor.find([make_person('u1')], lambda f: None)
    check('anymailfinder: Authorization is the bare key, no Bearer prefix',
          seen_headers.get('Authorization'), 'raw-key-123')


def test_anymailfinder_not_found() -> None:
    url = 'https://api.anymailfinder.com/v5.1/find-email/person'
    transport = FixtureTransport({url: ['anymailfinder_not_found']})
    vendor = Anymailfinder('key', transport=transport)
    results = vendor.find([make_person('u1')], lambda f: None)
    check('anymailfinder not_found: verdict', results[0].verdict, 'not_found')


def test_anymailfinder_v51_email_status_is_read() -> None:
    # The live v5.1 body (2026-10-08): `email_status`, not v5.0's `validation`.
    def transport(url, headers, body):
        return Response(status=200, body={
            'credits_charged': 0, 'email': 'juliasoniat@soniatrealty.com',
            'email_status': 'valid', 'valid_email': 'juliasoniat@soniatrealty.com'}, text='')

    vendor = Anymailfinder('key', transport=transport)
    results = vendor.find([make_person('u1')], lambda f: None)
    check('anymailfinder v5.1 valid: found', results[0].verdict, 'found')
    check('anymailfinder v5.1 valid: email carried through', results[0].email,
          'juliasoniat@soniatrealty.com')


def test_anymailfinder_risky_counts_as_found_not_verified() -> None:
    def transport(url, headers, body):
        return Response(status=200, body={'email': 'risky@example.com', 'validation': 'risky'},
                         text='')

    vendor = Anymailfinder('key', transport=transport)
    results = vendor.find([make_person('u1')], lambda f: None)
    check('anymailfinder risky: recorded as found (station 5 grades it)', results[0].verdict, 'found')
    check('anymailfinder risky: email carried through', results[0].email, 'risky@example.com')


# --------------------------------------------------------------- icypeas

IC_START_URL = 'https://app.icypeas.com/api/email-search'
IC_READ_URL = 'https://app.icypeas.com/api/bulk-single-searchs/read'
IC_SEARCH_ID = 'p_gfS5EB4liCGm90KDFC'


class FakeClock:
    """Stands in for `time.sleep` / `time.monotonic` so a poll test never
    waits: every sleep moves the clock forward by exactly what was asked."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def icypeas(reads: list[str], *, start: str = 'icypeas_start', interval: float = 3,
            timeout: float = 60) -> tuple[Icypeas, FixtureTransport, FakeClock]:
    transport = FixtureTransport({IC_START_URL: [start], IC_READ_URL: reads})
    vendor = Icypeas('key', transport=transport,
                     settings={'poll_interval_s': interval, 'poll_timeout_s': timeout})
    fake = FakeClock()
    vendor.sleep, vendor.clock = fake.sleep, fake.clock
    return vendor, transport, fake


def test_icypeas_found_and_debited_are_finds() -> None:
    # Live 2026-10-08 a find answered FOUND; the docs' example says DEBITED.
    for fixture, status in (('icypeas_found', 'FOUND'), ('icypeas_debited', 'DEBITED')):
        vendor, transport, _ = icypeas([fixture])
        paid: list = []
        results = vendor.find([make_person('u1', first='Jane', last='Doe, CPM')], paid.append)
        check(f'icypeas {status}: verdict', results[0].verdict, 'found')
        check(f'icypeas {status}: email', results[0].email, 'jane.doe@example.com')
        check(f'icypeas {status}: on-domain', results[0].off_domain, False)
        check(f'icypeas {status}: one credit', results[0].credits, 1)
        check(f'icypeas {status}: status of the read call kept', results[0].http_status, 200)
        check(f'icypeas {status}: detail records the status, certainty and search',
              results[0].detail, f'{status} certainty=ultra_sure mx=google search={IC_SEARCH_ID}')
        check(f'icypeas {status}: saved as it was found', paid, results)
    # the wire: a start, then a read of that search
    check('icypeas: start, then one read', [url for url, _ in transport.calls],
          [IC_START_URL, IC_READ_URL])
    check('icypeas: start body, credentials stripped from the name', transport.calls[0][1],
          {'firstname': 'Jane', 'lastname': 'Doe', 'domainOrCompany': 'example.com'})
    check('icypeas: read body names the search', transport.calls[1][1], {'id': IC_SEARCH_ID})


def test_icypeas_auth_header_is_the_bare_key() -> None:
    seen: list[dict] = []

    def transport(url, headers, body):
        seen.append(dict(headers))
        return load_fixture('icypeas_start' if url == IC_START_URL else 'icypeas_found')

    vendor = Icypeas('the-key', transport=transport)
    vendor.sleep = lambda s: None
    vendor.find([make_person('u1')], lambda f: None)
    check('icypeas: Authorization is the key alone on every call',
          [h.get('Authorization') for h in seen], ['the-key', 'the-key'])


def test_icypeas_probable_is_found_not_verified() -> None:
    vendor, _, _ = icypeas(['icypeas_probable'])
    results = vendor.find([make_person('u1')], lambda f: None)
    check('icypeas probable: recorded as found (station 5 grades it)', results[0].verdict, 'found')
    check('icypeas probable: certainty kept in the detail',
          'certainty=probable' in results[0].detail, True)


def test_icypeas_best_certainty_wins() -> None:
    def transport(url, headers, body):
        if url == IC_START_URL:
            return load_fixture('icypeas_start')
        answer = load_fixture('icypeas_found')
        answer.body['items'][0]['results']['emails'] = [
            {'email': 'j.doe@example.com', 'certainty': 'probable'},
            {'email': 'jane@example.com', 'certainty': 'sure'}]
        return answer

    vendor = Icypeas('key', transport=transport)
    vendor.sleep = lambda s: None
    results = vendor.find([make_person('u1')], lambda f: None)
    check('icypeas: the surest address is the one kept', results[0].email, 'jane@example.com')


def test_icypeas_not_found_is_a_miss() -> None:
    vendor, _, _ = icypeas(['icypeas_not_found'])
    paid: list = []
    results = vendor.find([make_person('u1')], paid.append)
    check('icypeas NOT_FOUND: verdict', results[0].verdict, 'not_found')
    check('icypeas NOT_FOUND: no email', results[0].email, None)
    check('icypeas NOT_FOUND: nothing paid for', paid, [])
    check('icypeas NOT_FOUND: status kept', results[0].http_status, 200)


def test_icypeas_polls_until_the_search_is_done() -> None:
    vendor, transport, fake = icypeas(
        ['icypeas_scheduled', 'icypeas_in_progress', 'icypeas_found'], interval=2)
    results = vendor.find([make_person('u1')], lambda f: None)
    check('icypeas pending then found: verdict', results[0].verdict, 'found')
    check('icypeas pending then found: three reads',
          [url for url, _ in transport.calls].count(IC_READ_URL), 3)
    check('icypeas pending then found: waits the interval before every read',
          fake.sleeps, [2, 2, 2])


def test_icypeas_poll_timeout_is_an_error_never_a_miss() -> None:
    vendor, transport, fake = icypeas(['icypeas_in_progress'], interval=3, timeout=9)
    paid: list = []
    results = vendor.find([make_person('u1')], paid.append)
    check('icypeas timeout: verdict error', results[0].verdict, 'error')
    check('icypeas timeout: reads stop at the timeout',
          [url for url, _ in transport.calls].count(IC_READ_URL), 3)
    check('icypeas timeout: waited no longer than the timeout', fake.now, 9)
    check('icypeas timeout: detail names the state and the search', results[0].detail,
          f'http_200: still IN_PROGRESS after 9s of polling, search {IC_SEARCH_ID}')
    check('icypeas timeout: status of the last read kept', results[0].http_status, 200)
    check('icypeas timeout: nothing paid for', paid, [])


def test_icypeas_401_is_an_error_and_never_polls() -> None:
    vendor, transport, fake = icypeas(['icypeas_found'], start='icypeas_unauthorized')
    results = vendor.find([make_person('u1')], lambda f: None)
    check('icypeas 401: verdict error', results[0].verdict, 'error')
    check('icypeas 401: status kept', results[0].http_status, 401)
    check('icypeas 401: detail', results[0].detail,
          'http_401: UnauthorizedAccessError Unauthorized access.')
    check('icypeas 401: no read was made', [url for url, _ in transport.calls], [IC_START_URL])
    check('icypeas 401: never waited', fake.sleeps, [])


def test_icypeas_credit_refusals() -> None:
    # A 402 naming credits (the shared classify) and the documented
    # INSUFFICIENT_FUNDS search status are both refusals, never misses.
    vendor, _, _ = icypeas(['icypeas_found'], start='icypeas_credits')
    results = vendor.find([make_person('u1')], lambda f: None)
    check('icypeas 402: refused', (results[0].verdict, results[0].http_status), ('refused', 402))

    vendor, _, _ = icypeas(['icypeas_insufficient_funds'])
    results = vendor.find([make_person('u1')], lambda f: None)
    check('icypeas INSUFFICIENT_FUNDS: refused', results[0].verdict, 'refused')
    check('icypeas INSUFFICIENT_FUNDS: detail', results[0].detail, 'http_200: INSUFFICIENT_FUNDS')

    # and they count toward the three-in-a-row stop like any refusal
    vendor, transport, _ = icypeas(['icypeas_insufficient_funds'])
    results = vendor.find([make_person(f'u{i}') for i in range(1, 6)], lambda f: None)
    check('icypeas: 3 refusals stop the adapter',
          [url for url, _ in transport.calls].count(IC_START_URL), 3)
    check('icypeas: all 5 refused', [r.verdict for r in results], ['refused'] * 5)


def test_icypeas_bad_answers_are_errors() -> None:
    # a validation error is HTTP 200 {"success": false}: an error, not an answer
    vendor, transport, _ = icypeas(['icypeas_found'], start='icypeas_validation')
    results = vendor.find([make_person('u1')], lambda f: None)
    check('icypeas validation error: verdict', results[0].verdict, 'error')
    check('icypeas validation error: no read', len(transport.calls), 1)
    # BAD_INPUT is Icypeas saying it could not search: an error
    vendor, _, _ = icypeas(['icypeas_bad_input'])
    results = vendor.find([make_person('u1')], lambda f: None)
    check('icypeas BAD_INPUT: error', (results[0].verdict, results[0].detail),
          ('error', 'http_200: search BAD_INPUT'))
    # a start answer with no search id cannot be polled
    calls: list[str] = []

    def no_id(url, headers, body):
        calls.append(url)
        return Response(status=200, body={'success': True, 'item': {'status': 'NONE'}}, text='')

    results = Icypeas('key', transport=no_id).find([make_person('u1')], lambda f: None)
    check('icypeas start without an id: error', (results[0].verdict, results[0].detail),
          ('error', 'http_200: no search id in the start answer'))
    check('icypeas start without an id: no read', calls, [IC_START_URL])


# ----------------------------------------------------------------- enrow

EN_URL = 'https://api.enrow.io/email/find/single'
EN_SEARCH_ID = '0cf517bc-16e8-45bc-b967-ab9116b3c804'
EN_READ_URL = f'{EN_URL}?id={EN_SEARCH_ID}'


class RecordingTransport(FixtureTransport):
    """FixtureTransport that also keeps every call's headers."""

    def __init__(self, by_url):
        super().__init__(by_url)
        self.headers: list[dict] = []

    def __call__(self, url, headers, body):
        self.headers.append(dict(headers))
        return super().__call__(url, headers, body)


def enrow(reads: list[str], *, start: str = 'enrow_start', interval: float = 3,
          timeout: float = 60) -> tuple[Enrow, RecordingTransport, FakeClock]:
    transport = RecordingTransport({EN_URL: [start], EN_READ_URL: reads})
    vendor = Enrow('key', transport=transport,
                   settings={'poll_interval_s': interval, 'poll_timeout_s': timeout})
    fake = FakeClock()
    vendor.sleep, vendor.clock = fake.sleep, fake.clock
    return vendor, transport, fake


def test_enrow_found() -> None:
    vendor, transport, _ = enrow(['enrow_found'])
    paid: list = []
    results = vendor.find([make_person('u1', first='Jane', last='Doe, CPM')], paid.append)
    check('enrow valid: verdict', results[0].verdict, 'found')
    check('enrow valid: email', results[0].email, 'jane.doe@example.com')
    check('enrow valid: one credit, status kept', (results[0].credits, results[0].http_status),
          (1, 200))
    check('enrow valid: detail', results[0].detail,
          f'qualification=valid credits_used=1 search={EN_SEARCH_ID}')
    check('enrow valid: saved as it was found', paid, results)
    check('enrow: a POST to start, then a GET (no body) of that search',
          [(url, body) for url, body in transport.calls],
          [(EN_URL, {'fullname': 'Jane Doe', 'company_domain': 'example.com'}),
           (EN_READ_URL, None)])
    check('enrow: the key rides in x-api-key on every call',
          [h for h in transport.headers], [{'x-api-key': 'key'}] * 2)


def test_enrow_risky_is_found_not_verified() -> None:
    vendor, _, _ = enrow(['enrow_risky'])
    results = vendor.find([make_person('u1')], lambda f: None)
    check('enrow risky: recorded as found (station 5 grades it)', results[0].verdict, 'found')
    check('enrow risky: qualification kept', 'qualification=risky' in results[0].detail, True)


def test_enrow_invalid_is_a_miss() -> None:
    vendor, _, _ = enrow(['enrow_not_found'])
    paid: list = []
    results = vendor.find([make_person('u1')], paid.append)
    check('enrow invalid: not_found', (results[0].verdict, results[0].email), ('not_found', None))
    check('enrow invalid: nothing paid for', paid, [])


def test_enrow_polls_until_the_search_is_done() -> None:
    vendor, transport, fake = enrow(['enrow_ongoing', 'enrow_ongoing', 'enrow_found'])
    results = vendor.find([make_person('u1')], lambda f: None)
    check('enrow ongoing then valid: found', results[0].verdict, 'found')
    check('enrow ongoing then valid: three reads',
          [url for url, _ in transport.calls].count(EN_READ_URL), 3)
    check('enrow ongoing then valid: waits before every read', fake.sleeps, [3, 3, 3])


def test_enrow_poll_timeout_is_an_error_never_a_miss() -> None:
    vendor, transport, fake = enrow(['enrow_ongoing'], interval=3, timeout=9)
    results = vendor.find([make_person('u1')], lambda f: None)
    check('enrow timeout: error', results[0].verdict, 'error')
    check('enrow timeout: detail', results[0].detail,
          f'http_202: still ongoing after 9s of polling, search {EN_SEARCH_ID}')
    check('enrow timeout: last status kept', results[0].http_status, 202)
    check('enrow timeout: stopped at the timeout', (fake.now,
          [url for url, _ in transport.calls].count(EN_READ_URL)), (9, 3))


def test_enrow_401_is_an_error_and_never_polls() -> None:
    vendor, transport, fake = enrow(['enrow_found'], start='enrow_unauthorized')
    results = vendor.find([make_person('u1')], lambda f: None)
    check('enrow 401: error', (results[0].verdict, results[0].http_status, results[0].detail),
          ('error', 401, 'http_401: This apikey is not valid'))
    check('enrow 401: no read, no wait', (len(transport.calls), fake.sleeps), (1, []))


def test_enrow_402_is_a_refusal() -> None:
    vendor, transport, _ = enrow(['enrow_found'], start='enrow_credits')
    results = vendor.find([make_person(f'u{i}') for i in range(1, 6)], lambda f: None)
    check('enrow 402: refused, detail from `reason`', (results[0].verdict, results[0].detail),
          ('refused', 'http_402: Insufficient credits'))
    check('enrow 402: three in a row stop the adapter', len(transport.calls), 3)
    check('enrow 402: all 5 refused', [r.verdict for r in results], ['refused'] * 5)


def test_enrow_unknown_search_is_an_error() -> None:
    vendor, _, _ = enrow(['enrow_unknown_search'])
    results = vendor.find([make_person('u1')], lambda f: None)
    check('enrow 500 on read: error', (results[0].verdict, results[0].http_status),
          ('error', 500))


def test_transport_none_body_is_a_get() -> None:
    import urllib.request
    from .http import urllib_transport
    seen: list = []

    class Answer:
        status = 200

        def read(self):
            return b'{"qualification": "ongoing"}'

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(request, timeout=None):
        seen.append(request)
        return Answer()

    real = urllib.request.urlopen
    urllib.request.urlopen = fake_urlopen
    try:
        get = urllib_transport('https://api.enrow.io/email/find/single?id=x', {'x-api-key': 'k'},
                               None)
        urllib_transport('https://api.enrow.io/email/find/single', {'x-api-key': 'k'},
                         {'fullname': 'a b'})
    finally:
        urllib.request.urlopen = real
    check('transport: a None body is a GET with no payload and no Content-Type',
          (seen[0].get_method(), seen[0].data, seen[0].has_header('Content-type')),
          ('GET', None, False))
    check('transport: a dict body is still a JSON POST',
          (seen[1].get_method(), seen[1].data, seen[1].has_header('Content-type')),
          ('POST', b'{"fullname": "a b"}', True))
    check('transport: the GET answer is parsed', get.body, {'qualification': 'ongoing'})


# -------------------------------------------------------- common adapter rules


def test_three_consecutive_refusals_stop_the_adapter() -> None:
    url = 'https://app.findymail.com/api/search/name'
    transport = FixtureTransport(
        {url: ['findymail_credits', 'findymail_credits', 'findymail_credits', 'findymail_found']})
    vendor = Findymail('key', transport=transport)
    people = [make_person(f'u{i}') for i in range(1, 6)]  # 5 people, batch_size 1
    results = vendor.find(people, lambda f: None)
    check('3 refusals: only the first 3 people were actually contacted', len(transport.calls), 3)
    check('3 refusals: every one of the 5 still gets a verdict', len(results), 5)
    check('3 refusals: first 3 refused', [r.verdict for r in results[:3]],
          ['refused', 'refused', 'refused'])
    check('3 refusals: the remaining 2 are refused too, without ever being contacted',
          [r.verdict for r in results[3:]], ['refused', 'refused'])


def test_single_refusal_then_success_does_not_stop_the_adapter() -> None:
    url = 'https://app.findymail.com/api/search/name'
    transport = FixtureTransport({url: ['findymail_credits', 'findymail_found', 'findymail_found']})
    vendor = Findymail('key', transport=transport)
    people = [make_person('u1'), make_person('u2'), make_person('u3')]
    results = vendor.find(people, lambda f: None)
    check('single refusal: all 3 people were actually contacted', len(transport.calls), 3)
    check('single refusal: verdicts', [r.verdict for r in results],
          ['refused', 'found', 'found'])


def test_on_found_called_before_the_next_request() -> None:
    url = 'https://app.findymail.com/api/search/name'
    events: list[tuple] = []

    class OrderTrackingTransport(FixtureTransport):
        def __call__(self, url, headers, body):
            events.append(('request', url))
            return super().__call__(url, headers, body)

    transport = OrderTrackingTransport({url: ['findymail_found', 'findymail_found']})
    vendor = Findymail('key', transport=transport)

    def on_found(find):
        events.append(('on_found', find.person_id))

    vendor.find([make_person('u1'), make_person('u2')], on_found)
    check('ordering: request, on_found, request, on_found', events, [
        ('request', url),
        ('on_found', 'person:example.com:u1'),
        ('request', url),
        ('on_found', 'person:example.com:u2'),
    ])


def test_vendor_error_transport_failure() -> None:
    url = 'https://api.anymailfinder.com/v5.1/find-email/person'
    transport = FixtureTransport({url: ['vendor_error']})
    vendor = Anymailfinder('key', transport=transport)
    results = vendor.find([make_person('u1')], lambda f: None)
    check('vendor error: verdict', results[0].verdict, 'error')


def test_unparseable_body_is_a_vendor_error() -> None:
    def transport(url, headers, body):
        return Response(status=200, body=None, text='<html>not json</html>')

    vendor = Findymail('key', transport=transport)
    results = vendor.find([make_person('u1')], lambda f: None)
    check('unparseable body: verdict error', results[0].verdict, 'error')
    check('unparseable body: detail names the status and body head',
          results[0].detail.startswith('http_200: <html>not json</html>'), True)


def test_refusal_reset_counter_does_not_persist_across_error() -> None:
    # a transport error resets the counter too ("any non-refusal response"),
    # so two errors sandwiching a refusal never trips the 3-strike rule.
    url = 'https://app.findymail.com/api/search/name'
    transport = FixtureTransport(
        {url: ['findymail_credits', 'vendor_error', 'findymail_credits', 'findymail_found']})
    vendor = Findymail('key', transport=transport)
    people = [make_person(f'u{i}') for i in range(1, 5)]
    results = vendor.find(people, lambda f: None)
    check('reset across error: all 4 people contacted, never stopped early', len(transport.calls), 4)
    check('reset across error: verdicts', [r.verdict for r in results],
          ['refused', 'error', 'refused', 'found'])


# ------------------------------------------- vendor error shapes (2026-10-08)

FM_URL = 'https://app.findymail.com/api/search/name'
PR_URL = 'https://api.prospeo.io/bulk-enrich-person'
AM_URL = 'https://api.anymailfinder.com/v5.1/find-email/person'
_ADAPTERS = {'findymail': (Findymail, FM_URL), 'prospeo': (Prospeo, PR_URL),
             'anymailfinder': (Anymailfinder, AM_URL), 'icypeas': (Icypeas, IC_START_URL),
             'enrow': (Enrow, EN_URL)}

# fixture -> the verdict every person in the call must get. Each fixture is
# a vendor's documented error shape (its `source` says where from). None of
# them may ever read as not_found: that stamps contact_checked_at and locks
# the person out of lookups for 30 days.
ERROR_SHAPES = {
    'prospeo_insufficient_credits': 'refused',   # 400 error_code INSUFFICIENT_CREDITS
    'prospeo_internal_error': 'error',           # 400 error_code INTERNAL_ERROR
    'prospeo_invalid_api_key': 'error',          # 400 error_code INVALID_API_KEY (seen live)
    'prospeo_quota': 'refused',                  # 402 + a credits message
    'findymail_credits': 'refused',              # 402
    'findymail_paused': 'refused',               # 423 Subscription is paused
    'findymail_credits_200': 'refused',          # 200 {"error": "Not enough credits"}
    'findymail_unauthenticated': 'error',        # 401
    'findymail_server_error': 'error',           # 500
    'anymailfinder_credits': 'refused',          # 402
    'anymailfinder_upgrade_needed': 'refused',   # 402 upgrade_needed
    'anymailfinder_bad_request': 'error',        # 400 bad_request
    'anymailfinder_unauthorized': 'error',       # 401 unauthorized
    # Icypeas start-call errors: classify reads them, no poll is ever made
    'icypeas_unauthorized': 'error',             # 401 UnauthorizedAccessError
    'icypeas_rate_limited': 'error',             # 429 RateLimitExceededError (a throttle)
    'icypeas_credits': 'refused',                # 402 + a credits message
    'icypeas_validation': 'error',               # 200 {"success": false, validationErrors}
    # Enrow start-call errors
    'enrow_unauthorized': 'error',               # 401 This apikey is not valid
    'enrow_credits': 'refused',                  # 402 {"reason": "Insufficient credits"}
    'enrow_rate_limited': 'error',               # 429 Too Many Requests (a throttle)
    'enrow_bad_request': 'error',                # 400 missing fullname
}


def test_vendor_error_shapes_are_never_not_found() -> None:
    for name, want in ERROR_SHAPES.items():
        cls, url = _ADAPTERS[name.split('_', 1)[0]]
        status = load_fixture(name).status
        found_calls: list = []
        people = [make_person('u1'), make_person('u2')]
        vendor = cls('key', transport=FixtureTransport({url: [name]}))
        results = vendor.find(people[:cls.batch_size], found_calls.append)
        check(f'{name}: verdict', {r.verdict for r in results}, {want})
        check(f'{name}: the HTTP status is kept', {r.http_status for r in results}, {status})
        check(f'{name}: detail names the status',
              all(r.detail.startswith(f'http_{status}: ') for r in results), True)
        check(f'{name}: nobody paid for', found_calls, [])


def test_prospeo_error_covers_the_whole_batch() -> None:
    """One 400 INTERNAL_ERROR answers a batch of up to 50: every person in it
    is an error, none a miss (this body used to reach `_parse`, find no
    matched/not_matched list and read as not_found for all 50)."""
    people = [make_person(f'u{i}') for i in range(1, 4)]
    results = Prospeo('key', transport=FixtureTransport({PR_URL: ['prospeo_internal_error']})
                      ).find(people, lambda f: None)
    check('prospeo 400: one verdict per person', len(results), 3)
    check('prospeo 400: all errors', [r.verdict for r in results], ['error'] * 3)
    check('prospeo 400: detail', results[0].detail, 'http_400: INTERNAL_ERROR')


def test_prospeo_no_match_400_is_a_miss() -> None:
    """Live 2026-10-08: Prospeo answers a batch with no match as HTTP 400
    `error_code: NO_MATCH`. That is its answer, so every person is a miss,
    never an error (an error is retried forever)."""
    def transport(url, headers, body):
        return Response(status=400, body={'error': True, 'error_code': 'NO_MATCH'}, text='')

    people = [make_person(f'u{i}') for i in range(1, 3)]
    results = Prospeo('key', transport=transport).find(people, lambda f: None)
    check('prospeo NO_MATCH: every person a miss', [r.verdict for r in results],
          ['not_found'] * 2)
    check('prospeo NO_MATCH: status kept', results[0].http_status, 400)


def test_prospeo_invalid_datapoints_is_not_a_miss() -> None:
    """A record in `invalid_datapoints` was never tried: an error. A record
    in `not_matched` was tried and missed: not_found."""
    people = [make_person('u1'), make_person('u2')]
    results = Prospeo('key', transport=FixtureTransport({PR_URL: ['prospeo_invalid_datapoints']})
                      ).find(people, lambda f: None)
    by_id = {r.person_id: r for r in results}
    check('invalid_datapoints: u1 error', (by_id['person:example.com:u1'].verdict,
                                           by_id['person:example.com:u1'].detail),
          ('error', 'http_200: invalid_datapoints: Prospeo did not try the record'))
    check('not_matched: u2 not_found', by_id['person:example.com:u2'].verdict, 'not_found')
    check('an answer carries its status too', by_id['person:example.com:u2'].http_status, 200)


def test_classify() -> None:
    def resp(status, body, text=''):
        return Response(status=status, body=body, text=text)
    check('2xx answer', classify(resp(200, {'contact': None})), (None, ''))
    check("Prospeo success (error: false) is an answer",
          classify(resp(200, {'error': False, 'matched': [], 'not_matched': ['x']})), (None, ''))
    check('success data naming a limit is an answer',
          classify(resp(200, {'contact': {'domain': 'limitlesspm.com',
                                          'email': 'a@limitlesspm.com'}}))[0], None)
    check('403 with a credits message is a refusal',
          classify(resp(403, {'message': 'Your plan has no API credits left'}))[0], 'refused')
    check('403 with any other message is an error',
          classify(resp(403, {'message': 'Forbidden'})), ('error', 'http_403: Forbidden'))
    check('bare 403 page naming a limit is still an error, never a refusal',
          classify(resp(403, None, 'rate limit page'))[0], 'error')
    check('plain-text 500 is an error', classify(resp(500, None, 'Bad Gateway')),
          ('error', 'http_500: Bad Gateway'))
    check('a 404 with a JSON body is an error, never a miss',
          classify(resp(404, {'error': 'not_found', 'message': 'The requested resource could not '
                                                              'be found.'}))[0], 'error')
    check('429 is an error, never a refusal (2026-10-16)',
          classify(resp(429, {'message': 'Too Many Attempts.'}))[0], 'error')
    check('no answer at all', classify(resp(0, None, 'connection reset')),
          ('error', 'connection reset'))
    check('RATE_LIMITED is a throttle, not a refusal', classify(resp(400, {
        'error': True, 'error_code': 'RATE_LIMITED'}))[0], 'error')
    check('a 2xx saying success: false is an error (Icypeas validation)',
          classify(resp(200, {'success': False, 'validationErrors': []}, '{"success": false}')),
          ('error', 'http_200: {"success": false}'))
    check('success: true is an answer', classify(resp(200, {'success': True, 'item': {}})),
          (None, ''))


# --------------------------------------------------------------- build_vendors


def test_build_vendors_skips_missing_keys() -> None:
    config = {'finder_order': ['findymail', 'prospeo', 'anymailfinder']}
    env = {'FINDYMAIL_API_KEY': 'a', 'ANYMAILFINDER_API_KEY': 'b'}  # no prospeo key
    vendors = build_vendors(config, env)
    check('build_vendors: only keyed vendors built, order preserved',
          [v.name for v in vendors], ['findymail', 'anymailfinder'])


def test_build_vendors_no_keys_at_all() -> None:
    vendors = build_vendors({'finder_order': ['findymail', 'prospeo', 'anymailfinder']}, {})
    check('build_vendors: empty env builds nothing, never a crash', vendors, [])


def test_icypeas_and_enrow_are_rungs_four_and_five() -> None:
    # dropped from finder_order 2026-10-16; restoring them is that one line
    cfg = load_config()
    check('config: three rungs, icypeas and enrow dropped', cfg['finder_order'],
          ['findymail', 'prospeo', 'anymailfinder'])
    check('config: prices per find', (cfg['unit_cost_usd']['icypeas_find'],
                                      cfg['unit_cost_usd']['enrow_find']), (0.019, 0.017))
    cfg = {**cfg, 'finder_order': cfg['finder_order'] + ['icypeas', 'enrow']}
    env = {'FINDYMAIL_API_KEY': 'a', 'PROSPEO_API_KEY': 'b', 'ANYMAILFINDER_API_KEY': 'c',
           'ICYPEAS_API_KEY': 'd', 'ENROW_API_KEY': 'e'}
    vendors = build_vendors(cfg, env)
    check('build_vendors: five rungs in order', [v.name for v in vendors],
          ['findymail', 'prospeo', 'anymailfinder', 'icypeas', 'enrow'])
    for vendor in vendors[3:]:
        check(f'build_vendors: {vendor.name} gets its poll settings from config',
              (vendor.poll_interval_s, vendor.poll_timeout_s),
              (float(cfg[vendor.name]['poll_interval_s']),
               float(cfg[vendor.name]['poll_timeout_s'])))
    for key, name in (('ICYPEAS_API_KEY', 'icypeas'), ('ENROW_API_KEY', 'enrow')):
        without = {k: v for k, v in env.items() if k != key}
        check(f'build_vendors: no {key}, no {name} rung',
              name in [v.name for v in build_vendors(cfg, without)], False)


def test_waterfall_missing_polling_keys_skip_their_rungs() -> None:
    p = make_person('u1')
    stage = new_stage()
    anymailfinder = Anymailfinder('key', transport=FixtureTransport(
        {AM_URL: ['anymailfinder_not_found']}))
    found, not_found = run_waterfall(
        [p], stage, vendors=[anymailfinder], on_found=lambda f: None, budget=no_cap_budget(),
        config={'finder_order': ['anymailfinder', 'icypeas', 'enrow']})
    stopped = stage.to_dict()['stopped']
    check('missing icypeas/enrow keys: the earlier miss still decides the row',
          (found, not_found, [s['reason'] for s in stopped]), ([], [p], ['finder:not_found']))
    check('missing icypeas/enrow keys: each skipped rung is flagged',
          [(f['reason'], f['detail']) for f in stage.to_dict()['flags']],
          [('finder:vendor_error', 'no_api_key')] * 2)
    check('missing icypeas/enrow keys: balances', balanced(stage), True)


def test_waterfall_icypeas_finds_after_three_misses() -> None:
    p = make_person('u3')  # prospeo_bulk names u3 in not_matched
    stage = new_stage()
    budget = Budget(cap_usd=100.0, unit_cost={'icypeas_find': 0.019})
    vendor, _, _ = icypeas(['icypeas_scheduled', 'icypeas_found'])
    rungs = [Findymail('key', transport=FixtureTransport({FM_URL: ['findymail_not_found']})),
             Prospeo('key', transport=FixtureTransport({PR_URL: ['prospeo_bulk']})),
             Anymailfinder('key', transport=FixtureTransport({AM_URL: ['anymailfinder_not_found']})),
             vendor]
    calls: list = []
    found, not_found = run_waterfall(
        [p], stage, vendors=rungs, on_found=lambda f: None, budget=budget,
        config={'finder_order': ['findymail', 'prospeo', 'anymailfinder', 'icypeas']},
        calls=calls)
    check('rung 4: found by icypeas', (found, p.email_source, p.email),
          ([p], 'icypeas', 'jane.doe@example.com'))
    check('rung 4: every rung answered in order', [(c['vendor'], c['verdict']) for c in calls],
          [('findymail', 'not_found'), ('prospeo', 'not_found'),
           ('anymailfinder', 'not_found'), ('icypeas', 'found')])
    check('rung 4: charged one icypeas find', budget.by_kind.get('icypeas_find'), 0.019)
    check('rung 4: balances', balanced(stage), True)


def test_waterfall_enrow_finds_after_icypeas_misses() -> None:
    p = make_person('u1')
    stage = new_stage()
    budget = Budget(cap_usd=100.0, unit_cost={'icypeas_find': 0.019, 'enrow_find': 0.017})
    rung4, _, _ = icypeas(['icypeas_not_found'])
    rung5, _, _ = enrow(['enrow_ongoing', 'enrow_found'])
    calls: list = []
    found, _ = run_waterfall(
        [p], stage, vendors=[rung4, rung5], on_found=lambda f: None, budget=budget,
        config={'finder_order': ['icypeas', 'enrow']}, calls=calls)
    check('rung 5: found by enrow', (found, p.email_source), ([p], 'enrow'))
    check('rung 5: icypeas missed first', [(c['vendor'], c['verdict']) for c in calls],
          [('icypeas', 'not_found'), ('enrow', 'found')])
    check('rung 5: only the enrow find is charged', budget.by_kind,
          {'icypeas_find': 0.0, 'enrow_find': 0.017})
    check('rung 5: balances', balanced(stage), True)


# --------------------------------------------------------------- run_waterfall


def test_waterfall_ordering_found_never_reaches_the_next_vendor() -> None:
    fm_url = 'https://app.findymail.com/api/search/name'
    pr_url = 'https://api.prospeo.io/bulk-enrich-person'
    fm_transport = FixtureTransport({fm_url: ['findymail_found', 'findymail_not_found']})
    pr_transport = FixtureTransport({pr_url: ['prospeo_bulk']})
    findymail = Findymail('key', transport=fm_transport)
    prospeo = Prospeo('key', transport=pr_transport)

    account = make_account()
    p1 = make_person('found-at-findymail', account=account)
    p2 = make_person('u1', account=account)  # matches prospeo_bulk's found identifier

    stage = new_stage()
    found, not_found = run_waterfall(
        [p1, p2], stage, vendors=[findymail, prospeo], on_found=lambda f: None,
        budget=no_cap_budget(), config={'finder_order': ['findymail', 'prospeo']})

    check('waterfall: p1 found at findymail', p1.email_source, 'findymail')
    check('waterfall: p2 missed findymail, found at prospeo', p2.email_source, 'prospeo')
    check('waterfall: prospeo called exactly once (only p2 remained)', len(pr_transport.calls), 1)
    sent_ids = {rec['identifier'] for rec in pr_transport.calls[0][1]['data']}
    check('waterfall: p1 never sent to prospeo, only p2 was',
          (p1.ledger_id in sent_ids, p2.ledger_id in sent_ids), (False, True))
    check('waterfall: both people found', {p.ledger_id for p in found}, {p1.ledger_id, p2.ledger_id})
    check('waterfall: nobody left unfound', not_found, [])
    check('waterfall balances', balanced(stage), True)


def test_waterfall_off_domain_flag_kept_not_dropped() -> None:
    url = 'https://api.prospeo.io/bulk-enrich-person'
    transport = FixtureTransport({url: ['prospeo_bulk']})
    prospeo = Prospeo('key', transport=transport)
    p = make_person('u2')  # priya.k@partnersite.com in the fixture — off-domain
    stage = new_stage()
    found, not_found = run_waterfall(
        [p], stage, vendors=[prospeo], on_found=lambda f: None,
        budget=no_cap_budget(), config={'finder_order': ['prospeo']})
    check('off-domain: kept in the found list, not dropped', found, [p])
    check('off-domain: email still set', p.email, 'priya.k@partnersite.com')
    flags = [f['reason'] for f in stage.to_dict()['flags']]
    check('off-domain: flagged exactly once with finder:off_domain', flags, ['finder:off_domain'])
    check('off-domain balances', balanced(stage), True)


def test_waterfall_credits_exhausted_is_its_own_reason() -> None:
    url = 'https://app.findymail.com/api/search/name'
    transport = FixtureTransport({url: ['findymail_credits'] * 3})
    findymail = Findymail('key', transport=transport)
    people = [make_person(f'u{i}') for i in range(1, 5)]  # 4th auto-refused, never contacted
    stage = new_stage()
    found, not_found = run_waterfall(
        people, stage, vendors=[findymail], on_found=lambda f: None,
        budget=no_cap_budget(), config={'finder_order': ['findymail']})
    reasons = [s['reason'] for s in stage.to_dict()['stopped']]
    check('credits exhausted: all 4 stopped finder:credits_exhausted',
          reasons.count('finder:credits_exhausted'), 4)
    check('credits exhausted: never mis-recorded as finder:not_found',
          'finder:not_found' in reasons, False)
    check('credits exhausted: nobody in found or not_found', (found, not_found), ([], []))
    check('credits exhausted balances', balanced(stage), True)


def test_waterfall_vendor_error_missing_api_key() -> None:
    stage = new_stage()
    found, not_found = run_waterfall(
        [make_person('u1')], stage, vendors=[], on_found=lambda f: None,
        budget=no_cap_budget(), config={'finder_order': ['findymail']})
    stopped = stage.to_dict()['stopped']
    check('missing vendor: one stop', len(stopped), 1)
    check('missing vendor: reason and detail',
          (stopped[0]['reason'], stopped[0]['detail']), ('finder:vendor_error', 'no_api_key'))
    check('missing vendor balances', balanced(stage), True)


def test_waterfall_refusal_falls_through_to_the_next_vendor() -> None:
    # Findymail is out of credits for this row; Prospeo is funded and finds
    # them — the row must NOT be terminated at rung 1 just because rung 1
    # refused it (reasons.py: a refusal means "we didn't get to try").
    fm_url = 'https://app.findymail.com/api/search/name'
    pr_url = 'https://api.prospeo.io/bulk-enrich-person'
    fm_transport = FixtureTransport({fm_url: ['findymail_credits']})
    pr_transport = FixtureTransport({pr_url: ['prospeo_bulk']})
    findymail = Findymail('key', transport=fm_transport)
    prospeo = Prospeo('key', transport=pr_transport)

    p = make_person('u1')  # found in prospeo_bulk's fixture
    stage = new_stage()
    found, not_found = run_waterfall(
        [p], stage, vendors=[findymail, prospeo], on_found=lambda f: None,
        budget=no_cap_budget(), config={'finder_order': ['findymail', 'prospeo']})

    check('refusal fall-through: prospeo was actually called', len(pr_transport.calls), 1)
    check('refusal fall-through: person ends up found', found, [p])
    check('refusal fall-through: found via prospeo, not findymail', p.email_source, 'prospeo')
    check('refusal fall-through: nobody left unfound', not_found, [])
    reasons = [s['reason'] for s in stage.to_dict()['stopped']]
    check('refusal fall-through: no terminal credits_exhausted stop', reasons, [])
    flags = [f['reason'] for f in stage.to_dict()['flags']]
    check('refusal fall-through: the refusal itself is recorded as a flag',
          'finder:credits_exhausted' in flags, True)
    check('refusal fall-through balances', balanced(stage), True)


def test_waterfall_refused_everywhere_still_stops_credits_exhausted() -> None:
    # Refused by every configured vendor, in turn — no vendor ever actually
    # tried this row, so the terminal reason stays finder:credits_exhausted,
    # not finder:not_found (the two must never be conflated either way).
    fm_url = 'https://app.findymail.com/api/search/name'
    fm_transport = FixtureTransport({fm_url: ['findymail_credits']})
    findymail = Findymail('key', transport=fm_transport)

    am_calls: list[dict] = []

    def am_refuses(url, headers, body):
        am_calls.append(body)
        return Response(status=402, body={'message': 'quota exceeded'}, text='')

    anymailfinder = Anymailfinder('key', transport=am_refuses)

    p = make_person('u1')
    stage = new_stage()
    found, not_found = run_waterfall(
        [p], stage, vendors=[findymail, anymailfinder], on_found=lambda f: None,
        budget=no_cap_budget(), config={'finder_order': ['findymail', 'anymailfinder']})

    check('refused everywhere: both vendors were tried',
          (len(fm_transport.calls), len(am_calls)), (1, 1))
    check('refused everywhere: nobody found or not_found', (found, not_found), ([], []))
    reasons = [s['reason'] for s in stage.to_dict()['stopped']]
    check('refused everywhere: terminal reason is credits_exhausted',
          reasons, ['finder:credits_exhausted'])
    check('refused everywhere balances', balanced(stage), True)


def test_waterfall_missing_vendor_rung_is_skipped_not_fatal() -> None:
    # Findymail Business isn't decided yet (no key -> not built), but
    # Prospeo is funded — the missing rung must be skipped, not abort the
    # whole waterfall for a row a later, available vendor could still find.
    pr_url = 'https://api.prospeo.io/bulk-enrich-person'
    pr_transport = FixtureTransport({pr_url: ['prospeo_bulk']})
    prospeo = Prospeo('key', transport=pr_transport)

    p = make_person('u1')  # found in prospeo_bulk's fixture
    stage = new_stage()
    found, not_found = run_waterfall(
        [p], stage, vendors=[prospeo],  # findymail never built: no key
        on_found=lambda f: None, budget=no_cap_budget(),
        config={'finder_order': ['findymail', 'prospeo']})

    check('missing rung skipped: prospeo was actually called', len(pr_transport.calls), 1)
    check('missing rung skipped: person ends up found', found, [p])
    check('missing rung skipped: nobody left unfound', not_found, [])
    reasons = [s['reason'] for s in stage.to_dict()['stopped']]
    check('missing rung skipped: no terminal vendor_error stop', reasons, [])
    flags = [f['reason'] for f in stage.to_dict()['flags']]
    check('missing rung skipped: the skip itself is recorded as a flag',
          'finder:vendor_error' in flags, True)
    check('missing rung skipped balances', balanced(stage), True)


def test_waterfall_every_rung_missing_stops_vendor_error() -> None:
    # No vendor at all was ever built for this row — the pre-existing,
    # correct terminal case: stays finder:vendor_error / no_api_key.
    stage = new_stage()
    found, not_found = run_waterfall(
        [make_person('u1')], stage, vendors=[], on_found=lambda f: None,
        budget=no_cap_budget(), config={'finder_order': ['findymail', 'prospeo']})
    stopped = stage.to_dict()['stopped']
    check('every rung missing: one stop', len(stopped), 1)
    check('every rung missing: reason and detail',
          (stopped[0]['reason'], stopped[0]['detail']), ('finder:vendor_error', 'no_api_key'))
    check('every rung missing: nobody in found or not_found', (found, not_found), ([], []))
    check('every rung missing balances', balanced(stage), True)


def test_waterfall_not_found_after_exhausting_every_rung() -> None:
    fm_url = 'https://app.findymail.com/api/search/name'
    pr_url = 'https://api.prospeo.io/bulk-enrich-person'
    am_url = 'https://api.anymailfinder.com/v5.1/find-email/person'
    fm_transport = FixtureTransport({fm_url: ['findymail_not_found']})
    pr_transport = FixtureTransport({pr_url: ['prospeo_bulk']})  # 'nobody' never appears in it
    am_transport = FixtureTransport({am_url: ['anymailfinder_not_found']})
    findymail = Findymail('key', transport=fm_transport)
    prospeo = Prospeo('key', transport=pr_transport)
    anymailfinder = Anymailfinder('key', transport=am_transport)

    p = make_person('nobody')
    stage = new_stage()
    found, not_found = run_waterfall(
        [p], stage, vendors=[findymail, prospeo, anymailfinder], on_found=lambda f: None,
        budget=no_cap_budget(),
        config={'finder_order': ['findymail', 'prospeo', 'anymailfinder']})

    check('not_found: ends in the not_found list', not_found, [p])
    check('not_found: every rung was actually tried',
          (len(fm_transport.calls), len(pr_transport.calls), len(am_transport.calls)), (1, 1, 1))
    reasons = {s['reason'] for s in stage.to_dict()['stopped']}
    check('not_found: single stop reason', reasons, {'finder:not_found'})
    check('not_found balances', balanced(stage), True)


def test_waterfall_vendor_error_falls_through() -> None:
    """Prospeo answers 400 INTERNAL_ERROR; Anymailfinder is asked next and
    finds the person. The error is a flag naming the vendor and its answer,
    never a stop (it used to end the row at that rung)."""
    prospeo = Prospeo('key', transport=FixtureTransport({PR_URL: ['prospeo_internal_error']}))
    am_transport = FixtureTransport({AM_URL: ['anymailfinder_found']})
    anymailfinder = Anymailfinder('key', transport=am_transport)
    p = make_person('u1')
    stage = new_stage()
    calls: list[dict] = []
    found, not_found = run_waterfall(
        [p], stage, vendors=[prospeo, anymailfinder], on_found=lambda f: None,
        budget=no_cap_budget(), config={'finder_order': ['prospeo', 'anymailfinder']},
        calls=calls)
    check('error fall-through: anymailfinder was asked', len(am_transport.calls), 1)
    check('error fall-through: found there', (found, p.email_source), ([p], 'anymailfinder'))
    check('error fall-through: no stop', stage.to_dict()['stopped'], [])
    check('error fall-through: the error is flagged with vendor and answer',
          [(f['reason'], f['detail']) for f in stage.to_dict()['flags']],
          [('finder:vendor_error', 'prospeo http_400: INTERNAL_ERROR')])
    check('error fall-through: every answer logged with its HTTP status',
          [(c['vendor'], c['http_status'], c['verdict']) for c in calls],
          [('prospeo', 400, 'error'), ('anymailfinder', 200, 'found')])
    check('error fall-through balances', balanced(stage), True)


def test_waterfall_only_errors_and_refusals_is_never_not_found() -> None:
    """The 30-day lockout follows `finder:not_found` alone, so a person no
    vendor ever answered must never stop with it: refused somewhere ->
    `finder:credits_exhausted`; only errors -> `finder:vendor_error` with
    the last one. A genuine miss anywhere still makes it not_found."""
    order = {'finder_order': ['findymail', 'prospeo', 'anymailfinder']}

    def vendors(fm: str, pr: str, am: str) -> list:
        return [Findymail('key', transport=FixtureTransport({FM_URL: [fm]})),
                Prospeo('key', transport=FixtureTransport({PR_URL: [pr]})),
                Anymailfinder('key', transport=FixtureTransport({AM_URL: [am]}))]

    stage = new_stage()
    found, not_found = run_waterfall(
        [make_person('u1')], stage,
        vendors=vendors('findymail_server_error', 'prospeo_insufficient_credits',
                        'anymailfinder_unauthorized'),
        on_found=lambda f: None, budget=no_cap_budget(), config=order)
    check('errors + a refusal: stops credits_exhausted, never not_found',
          ([s['reason'] for s in stage.to_dict()['stopped']], found, not_found),
          (['finder:credits_exhausted'], [], []))
    check('errors + a refusal: each rung flagged',
          [(f['reason'], f['detail'].split(':')[0]) for f in stage.to_dict()['flags']],
          [('finder:vendor_error', 'findymail http_500'),
           ('finder:credits_exhausted', 'prospeo http_400'),
           ('finder:vendor_error', 'anymailfinder http_401')])

    stage = new_stage()
    found, not_found = run_waterfall(
        [make_person('u1')], stage,
        vendors=vendors('findymail_unauthenticated', 'prospeo_internal_error',
                        'anymailfinder_bad_request'),
        on_found=lambda f: None, budget=no_cap_budget(), config=order)
    check('only errors: stops vendor_error with the last one',
          [(s['reason'], s['detail']) for s in stage.to_dict()['stopped']],
          [('finder:vendor_error', 'anymailfinder http_400: bad_request The request is missing '
                                   'required data or is improperly formatted.')])
    check('only errors: not in the not_found list', not_found, [])
    check('only errors balances', balanced(stage), True)

    stage = new_stage()
    found, not_found = run_waterfall(
        [make_person('u1')], stage,
        vendors=vendors('findymail_not_found', 'prospeo_insufficient_credits',
                        'anymailfinder_bad_request'),
        on_found=lambda f: None, budget=no_cap_budget(), config=order)
    check('one genuine miss among errors: not_found (a vendor did look)',
          [s['reason'] for s in stage.to_dict()['stopped']], ['finder:not_found'])


def test_waterfall_budget_exceeded_stops_the_remainder() -> None:
    """The cap affords 2 of 3 lookups at prospeo: those 2 are tried and the
    third stops finder:budget_exceeded. It used to refuse all three (the
    whole list was priced against the cap; batch loop-oct07-b1 lost 15 of
    21 lookups to that on 2026-10-07)."""
    fm_url = 'https://app.findymail.com/api/search/name'
    pr_url = 'https://api.prospeo.io/bulk-enrich-person'
    fm_transport = FixtureTransport({fm_url: ['findymail_not_found']})
    pr_transport = FixtureTransport({pr_url: ['prospeo_bulk']})
    findymail = Findymail('key', transport=fm_transport)
    prospeo = Prospeo('key', transport=pr_transport)
    people = [make_person(f'u{i}') for i in range(1, 4)]

    stage = new_stage()
    # findymail's estimate is 0 regardless of batch size (its unit cost
    # isn't in this map), so the guard never blocks it; at prospeo the cap
    # affords 2 people (0.04), never 3 (0.06).
    budget = Budget(cap_usd=0.05, unit_cost={'prospeo_find': 0.02})
    found, not_found = run_waterfall(
        people, stage, vendors=[findymail, prospeo], on_found=lambda f: None,
        budget=budget, config={'finder_order': ['findymail', 'prospeo']})

    check('budget: findymail was called (misses are free of the cap)', len(fm_transport.calls) > 0, True)
    check('budget: prospeo was called once, for the affordable people', len(pr_transport.calls), 1)
    stopped = stage.to_dict()['stopped']
    budget_stops = [s for s in stopped if s['reason'] == 'finder:budget_exceeded']
    check('budget: only the overflow person stops finder:budget_exceeded', len(budget_stops), 1)
    check('budget: never spends past the cap', budget.spent_usd <= budget.cap_usd, True)
    check('budget balances', balanced(stage), True)


def test_waterfall_budget_affords_nobody_stops_everyone() -> None:
    pr_url = 'https://api.prospeo.io/bulk-enrich-person'
    pr_transport = FixtureTransport({pr_url: ['prospeo_bulk']})
    prospeo = Prospeo('key', transport=pr_transport)
    people = [make_person(f'u{i}') for i in range(1, 4)]
    stage = new_stage()
    budget = Budget(cap_usd=0.01, unit_cost={'prospeo_find': 0.02})
    found, not_found = run_waterfall(
        people, stage, vendors=[prospeo], on_found=lambda f: None,
        budget=budget, config={'finder_order': ['prospeo']})
    check('budget 0 affordable: prospeo never called', len(pr_transport.calls), 0)
    reasons = {s['reason'] for s in stage.to_dict()['stopped']}
    check('budget 0 affordable: everyone stopped finder:budget_exceeded', reasons, {'finder:budget_exceeded'})
    check('budget 0 affordable: nobody found', (found, not_found), ([], []))
    check('budget 0 affordable: balances', balanced(stage), True)


def test_waterfall_charges_only_paid_finds() -> None:
    url = 'https://api.prospeo.io/bulk-enrich-person'
    transport = FixtureTransport({url: ['prospeo_bulk']})
    prospeo = Prospeo('key', transport=transport)
    # u1 and u2 are found in the fixture, u3 is not_matched, u4 is UNAVAILABLE
    people = [make_person(f'u{i}') for i in (1, 2, 3, 4)]
    stage = new_stage()
    budget = Budget(cap_usd=10.0, unit_cost={'prospeo_find': 0.02})
    run_waterfall(people, stage, vendors=[prospeo], on_found=lambda f: None,
                  budget=budget, config={'finder_order': ['prospeo']})
    check('waterfall: only the 2 real finds are charged, not the 2 misses',
          budget.by_kind.get('prospeo_find'), round(0.02 * 2, 4))


def test_waterfall_no_config_order_falls_back_to_vendor_list() -> None:
    url = 'https://app.findymail.com/api/search/name'
    transport = FixtureTransport({url: ['findymail_found']})
    findymail = Findymail('key', transport=transport)
    stage = new_stage()
    found, not_found = run_waterfall(
        [make_person('u1')], stage, vendors=[findymail], on_found=lambda f: None,
        budget=no_cap_budget(), config={})
    check('waterfall: empty config still runs the vendors it was given', len(found), 1)
    check('waterfall (no config order) balances', balanced(stage), True)


def test_server_error_is_retried_once() -> None:
    """Bug sweep 2026-10-09 #15: two Prospeo INTERNAL_ERROR batches left 100
    people untried. A 5xx or INTERNAL_ERROR is asked once more; any other
    error (a 401) is not, and a second failure stays an error."""
    people = [make_person('u1'), make_person('u2')]
    transport = FixtureTransport({PR_URL: ['prospeo_internal_error', 'prospeo_bulk']})
    results = Prospeo('key', transport=transport).find(people, lambda f: None)
    check('INTERNAL_ERROR: the batch is sent twice', len(transport.calls), 2)
    check('INTERNAL_ERROR then an answer: the answer is read',
          [r.verdict for r in results], ['found', 'found'])

    transport = FixtureTransport({FM_URL: ['findymail_server_error', 'findymail_found']})
    results = Findymail('key', transport=transport).find([make_person('u1')], lambda f: None)
    check('500 then found: asked twice, found', (len(transport.calls), results[0].verdict),
          (2, 'found'))

    transport = FixtureTransport({FM_URL: ['findymail_server_error']})
    results = Findymail('key', transport=transport).find([make_person('u1')], lambda f: None)
    check('500 twice: asked twice, still an error', (len(transport.calls), results[0].verdict),
          (2, 'error'))

    transport = FixtureTransport({FM_URL: ['findymail_unauthenticated', 'findymail_found']})
    results = Findymail('key', transport=transport).find([make_person('u1')], lambda f: None)
    check('401: not retried', (len(transport.calls), results[0].verdict), (1, 'error'))


def test_not_personal() -> None:
    """Bug sweep 2026-10-09 #17: a shared inbox, or an address with no trace
    of the name, is not the person's own."""
    from .finders import not_personal
    cases = [
        ('Marci', 'Patton', 'whisperhollow@bannerapartments.com', 'no trace'),
        ('Bob', 'Schmitz', 'info@bobschmitzproperties.com', 'shared inbox'),
        ('Leah', 'Smith', 'leasing@x.com', 'shared inbox'),
        ('Jane', 'Doe', 'Front.Desk1@x.com', 'shared inbox'),
        ('Jane', 'Doe', 'jane.doe@x.com', None),
        ('Jane', 'Doe', 'jdoe@x.com', None),
        ('Jane', 'Doe', 'jd@x.com', None),
        ('Lou', 'Nash', 'lou@x.com', None),
        ('Christopher', 'Lee', 'chris@x.com', None),
        ('Bo', 'Li', 'bli@x.com', None),
        ('Nancy', 'Ortiz', 'nancy@specialized247.com', None),
        ('Robert', 'Smith', 'bob@x.com', 'no trace'),
    ]
    for first, last, email, want in cases:
        got = not_personal(first, last, email)
        check(f'not_personal({first} {last}, {email})',
              None if got is None else ('shared inbox' if got.startswith('shared inbox')
                                        else 'no trace' if got.startswith('no trace') else got),
              want)


def test_waterfall_screen_rejects_and_continues() -> None:
    """A screened-out find is that vendor's miss: flagged, still charged
    (the vendor billed it), and the next vendor is asked."""
    from .finders import not_personal
    fm = FixtureTransport({FM_URL: ['findymail_found']})          # jane.doe@
    am = FixtureTransport({AM_URL: ['anymailfinder_found']})      # mark.evans@
    p = make_person('u1', 'Mark', 'Evans')
    stage = new_stage()
    budget = no_cap_budget()
    calls: list[dict] = []
    found, not_found = run_waterfall(
        [p], stage, vendors=[Findymail('key', transport=fm), Anymailfinder('key', transport=am)],
        on_found=lambda f: None, budget=budget,
        config={'finder_order': ['findymail', 'anymailfinder']}, calls=calls,
        screen=lambda person, email: not_personal(person.first_name, person.last_name, email))
    check('screen: the next vendor was asked', len(am.calls), 1)
    check('screen: found there', (found, p.email, p.email_source),
          ([p], 'mark.evans@example.com', 'anymailfinder'))
    check('screen: the rejected find is flagged',
          [(f['reason'], f['detail'].split(':')[0]) for f in stage.to_dict()['flags']],
          [('finder:rejected_find', 'findymail jane.doe@example.com')])
    check('screen: both finds charged (the vendor billed the rejected one)',
          set(budget.by_kind), {'findymail_find', 'anymailfinder_find'})
    check('screen: balances', balanced(stage), True)

    # only rejected finds: a vendor did answer, so it is a miss (not_found)
    stage = new_stage()
    p = make_person('u2', 'Marci', 'Patton')
    found, not_found = run_waterfall(
        [p], stage, vendors=[Findymail('key', transport=FixtureTransport({FM_URL: ['findymail_found']}))],
        on_found=lambda f: None, budget=no_cap_budget(), config={'finder_order': ['findymail']},
        screen=lambda person, email: not_personal(person.first_name, person.last_name, email))
    check('screen only: not_found', ([s['reason'] for s in stage.to_dict()['stopped']], not_found),
          (['finder:not_found'], [p]))
    check('screen only: no email kept', p.email, None)


def test_country_of_and_foreign_find() -> None:
    """Audit 2026-10-10 fix 10: a find whose country-code TLD differs from
    the account domain's is another company abroad. Second-level forms
    name their country; generic TLDs (.com/.net/.org/.us/.io) are none."""
    from .finders import country_of, foreign_find
    for domain, want in [
        ('mcgrath.com.au', 'au'), ('acme.co.uk', 'uk'), ('acme.co.nz', 'nz'),
        ('acme.org.uk', 'uk'), ('acme.ca', 'ca'), ('Acme.DE', 'de'), ('acme.com.co', 'co'),
        ('acme.com', None), ('acme.net', None), ('acme.org', None), ('acme.us', None),
        ('acme.io', None), ('acme.co', None), ('ci.madison.wi.us', None), ('acme.realty', None),
        ('', None), (None, None), ('localhost', None),
    ]:
        check(f'country_of({domain!r})', country_of(domain), want)
    for account, email, foreign in [
        ('mcgrathpg.com', 'ryangreer@mcgrath.com.au', True),   # the 10-09 send
        ('acme.com', 'jane@acme.ca', True),
        ('acme.ca', 'jane@acmegroup.com', True),
        ('acme.co.uk', 'jane@acme.com.au', True),
        ('acme.com', 'jane@acmepm.net', False),                 # sister domain at home
        ('acme.com', 'jane@acme.us', False),
        ('acme.com', 'jane@acme.com', False),
        ('acme.co.uk', 'jane@acmegroup.co.uk', False),
        ('acme.com', 'not-an-email', False),
        (None, 'jane@acme.com.au', False),
    ]:
        got = foreign_find(account, email)
        check(f'foreign_find({account!r}, {email!r})', got is not None, foreign)
    check('foreign_find: the reason names both sides',
          foreign_find('mcgrathpg.com', 'ryangreer@mcgrath.com.au'),
          'mcgrath.com.au is .au, the account mcgrathpg.com is a generic TLD')


def test_waterfall_foreign_find_falls_through() -> None:
    """A find abroad is that vendor's miss on every caller (no screen
    needed): flagged `finder:foreign_domain`, still charged (the vendor
    billed it), and the next vendor is asked. Same-country off-domain finds
    are still kept (test_waterfall_off_domain_flag_kept_not_dropped)."""
    account = make_account('mcgrathpg.com')

    def answer(email):
        return lambda url, headers, body: Response(
            status=200, body={'contact': {'email': email}} if 'findymail' in url
            else {'email': email, 'validation': 'valid'}, text='')

    p = make_person('u1', 'Ryan', 'Greer', account=account)
    stage = new_stage()
    budget = no_cap_budget()
    calls: list[dict] = []
    found, not_found = run_waterfall(
        [p], stage, vendors=[Findymail('key', transport=answer('ryangreer@mcgrath.com.au')),
                             Anymailfinder('key', transport=answer('ryan@mcgrathpg.com'))],
        on_found=lambda f: None, budget=budget,
        config={'finder_order': ['findymail', 'anymailfinder']}, calls=calls)
    check('foreign: the next vendor finds the real address',
          (found, p.email, p.email_source), ([p], 'ryan@mcgrathpg.com', 'anymailfinder'))
    check('foreign: flagged finder:foreign_domain at the rung that found it',
          [(f['reason'], f['detail'].split(':')[0]) for f in stage.to_dict()['flags']],
          [('finder:foreign_domain', 'findymail ryangreer@mcgrath.com.au')])
    check('foreign: recorded as a rejected find in the calls',
          calls[0]['detail'].startswith('rejected ryangreer@mcgrath.com.au: '), True)
    check('foreign: both finds charged', set(budget.by_kind),
          {'findymail_find', 'anymailfinder_find'})
    check('foreign: balances', balanced(stage), True)

    # only a find abroad: a vendor did answer, so it is a miss (not_found)
    p = make_person('u2', 'Ryan', 'Greer', account=account)
    stage = new_stage()
    found, not_found = run_waterfall(
        [p], stage, vendors=[Findymail('key', transport=answer('ryangreer@mcgrath.com.au'))],
        on_found=lambda f: None, budget=no_cap_budget(), config={'finder_order': ['findymail']})
    check('foreign only: not_found, no email kept',
          ([s['reason'] for s in stage.to_dict()['stopped']], not_found, p.email),
          (['finder:not_found'], [p], None))

    # a generic-TLD sister domain (.com vs .net) is kept, as before
    p = make_person('u3', 'Ryan', 'Greer', account=account)
    stage = new_stage()
    found, _ = run_waterfall(
        [p], stage, vendors=[Findymail('key', transport=answer('ryan@mcgrathpg.net'))],
        on_found=lambda f: None, budget=no_cap_budget(), config={'finder_order': ['findymail']})
    check('sister domain at home: kept, flagged off_domain only',
          (found, [f['reason'] for f in stage.to_dict()['flags']]), ([p], ['finder:off_domain']))


TESTS = [
    test_country_of_and_foreign_find,
    test_waterfall_foreign_find_falls_through,
    test_server_error_is_retried_once,
    test_not_personal,
    test_waterfall_screen_rejects_and_continues,
    test_prospeo_no_match_400_is_a_miss,
    test_credit_statuses,
    test_bare_403_is_an_error_not_a_credit_refusal,
    test_transport_default_headers_name_a_real_client,
    test_findymail_found,
    test_findymail_not_found,
    test_findymail_success_body_containing_credit_word_is_not_a_refusal,
    test_findymail_name_built_from_split_parts,
    test_prospeo_batch_split_and_identifier_roundtrip,
    test_prospeo_company_linkedin_url_included_when_known,
    test_prospeo_omits_company_linkedin_url_when_unknown,
    test_anymailfinder_found,
    test_anymailfinder_auth_header_has_no_bearer_prefix,
    test_anymailfinder_not_found,
    test_anymailfinder_risky_counts_as_found_not_verified,
    test_anymailfinder_v51_email_status_is_read,
    test_icypeas_found_and_debited_are_finds,
    test_icypeas_auth_header_is_the_bare_key,
    test_icypeas_probable_is_found_not_verified,
    test_icypeas_best_certainty_wins,
    test_icypeas_not_found_is_a_miss,
    test_icypeas_polls_until_the_search_is_done,
    test_icypeas_poll_timeout_is_an_error_never_a_miss,
    test_icypeas_401_is_an_error_and_never_polls,
    test_icypeas_credit_refusals,
    test_icypeas_bad_answers_are_errors,
    test_enrow_found,
    test_enrow_risky_is_found_not_verified,
    test_enrow_invalid_is_a_miss,
    test_enrow_polls_until_the_search_is_done,
    test_enrow_poll_timeout_is_an_error_never_a_miss,
    test_enrow_401_is_an_error_and_never_polls,
    test_enrow_402_is_a_refusal,
    test_enrow_unknown_search_is_an_error,
    test_transport_none_body_is_a_get,
    test_three_consecutive_refusals_stop_the_adapter,
    test_single_refusal_then_success_does_not_stop_the_adapter,
    test_on_found_called_before_the_next_request,
    test_vendor_error_transport_failure,
    test_unparseable_body_is_a_vendor_error,
    test_refusal_reset_counter_does_not_persist_across_error,
    test_vendor_error_shapes_are_never_not_found,
    test_prospeo_error_covers_the_whole_batch,
    test_prospeo_invalid_datapoints_is_not_a_miss,
    test_classify,
    test_build_vendors_skips_missing_keys,
    test_build_vendors_no_keys_at_all,
    test_icypeas_and_enrow_are_rungs_four_and_five,
    test_waterfall_missing_polling_keys_skip_their_rungs,
    test_waterfall_icypeas_finds_after_three_misses,
    test_waterfall_enrow_finds_after_icypeas_misses,
    test_waterfall_ordering_found_never_reaches_the_next_vendor,
    test_waterfall_off_domain_flag_kept_not_dropped,
    test_waterfall_credits_exhausted_is_its_own_reason,
    test_waterfall_vendor_error_missing_api_key,
    test_waterfall_refusal_falls_through_to_the_next_vendor,
    test_waterfall_refused_everywhere_still_stops_credits_exhausted,
    test_waterfall_missing_vendor_rung_is_skipped_not_fatal,
    test_waterfall_every_rung_missing_stops_vendor_error,
    test_waterfall_not_found_after_exhausting_every_rung,
    test_waterfall_vendor_error_falls_through,
    test_waterfall_only_errors_and_refusals_is_never_not_found,
    test_waterfall_budget_exceeded_stops_the_remainder,
    test_waterfall_budget_affords_nobody_stops_everyone,
    test_waterfall_charges_only_paid_finds,
    test_waterfall_no_config_order_falls_back_to_vendor_list,
]


def main() -> int:
    for fn in TESTS:
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} finder tests passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
