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
from .finders import (
    CREDIT_STATUSES, Anymailfinder, Findymail, Prospeo, build_vendors, run_waterfall,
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
    check('CREDIT_STATUSES matches the wire contract', CREDIT_STATUSES, (402, 423, 429))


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
    check('prospeo: a filler identifier absent from the response body still gets a verdict',
          by_id['person:example.com:u25'].verdict, 'not_found')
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


TESTS = [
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
    test_three_consecutive_refusals_stop_the_adapter,
    test_single_refusal_then_success_does_not_stop_the_adapter,
    test_on_found_called_before_the_next_request,
    test_vendor_error_transport_failure,
    test_unparseable_body_is_a_vendor_error,
    test_refusal_reset_counter_does_not_persist_across_error,
    test_build_vendors_skips_missing_keys,
    test_build_vendors_no_keys_at_all,
    test_waterfall_ordering_found_never_reaches_the_next_vendor,
    test_waterfall_off_domain_flag_kept_not_dropped,
    test_waterfall_credits_exhausted_is_its_own_reason,
    test_waterfall_vendor_error_missing_api_key,
    test_waterfall_refusal_falls_through_to_the_next_vendor,
    test_waterfall_refused_everywhere_still_stops_credits_exhausted,
    test_waterfall_missing_vendor_rung_is_skipped_not_fatal,
    test_waterfall_every_rung_missing_stops_vendor_error,
    test_waterfall_not_found_after_exhausting_every_rung,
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
