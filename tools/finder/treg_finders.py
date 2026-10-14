"""
tools/finder/treg_finders.py — the contact step's email finders and verifier
on treg.

Nothing in the contact step changes: these are `finders.Finder` adapters (one
person per call, pay-per-find, misses free) that `finders.build_vendors`
builds when a `treg_*` name is in `finder_order`, plus `TregVerifier`, which
answers the one call the verify station and the catch-all control make
(`run_actor(verifier_actor, {'emails': [...]})`) through Kitt's verifier
instead of Apify's vulnv. So the convention, the catch-all control, the
waterfall, the second pass and the outcome rules are our own, unchanged.

Waterfall order (`config['treg_finder_order']`): treg's measured catalog
numbers, cheapest expected cost per find first (price / hit rate, read
2026-10-13): Kitt $0.005 / 38% (its finds are verified, catch-all
included), QuickEnrich $0.0048 / 31%, AI Ark $0.0053 / 24% (LinkedIn URL
only), Tomba $0.0089 / 21%, Dropleads $0.018 / 20%, Prospeo $0.0245
(verified-only mode), Findymail $0.0198 / 14%, MoltSets $0.01 / 7%, Hunter
$0.0245 / 9% (bills its pattern guesses) last.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from .finders import Finder
from .http import Response
from .models import ApifyRun, Find, Person, split_name
from .treg import TregClient

_CLIENT: TregClient | None = None


def set_client(client: TregClient | None) -> None:
    """The run's treg client (its call log sits beside the run report)."""
    global _CLIENT
    _CLIENT = client


def client() -> TregClient:
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = TregClient.from_env()
    if _CLIENT is None:
        raise RuntimeError('TREG_TOKEN not set')
    return _CLIENT


def _as_response(r) -> Response:
    body = r.body if isinstance(r.body, dict) else ({'items': r.body} if isinstance(r.body, list) else None)
    status = r.status
    if r.treg_error and r.kind == 'balance':
        status = 402            # our prepaid balance: a refusal, never a miss
    return Response(status=status, body=body, text=r.text[:500])


def _email_ok(email) -> str | None:
    if isinstance(email, str) and '@' in email and '*' not in email:
        return email.strip().lower()
    return None


class TregFinder(Finder):
    endpoint = ''
    method = 'POST'
    batch_size = 1
    extra_headers: dict = {}

    def _request(self, person: Person) -> tuple[dict | None, dict | None] | None:
        """(query, body) for one person, or None when this vendor can't take
        them (no input it accepts): a miss without a call."""
        raise NotImplementedError

    def _email(self, body: dict) -> str | None:
        raise NotImplementedError

    def _send(self, batch: list[Person]) -> Response:
        person = batch[0]
        req = self._request(person)
        if req is None:
            return Response(status=200, body={'_skipped': True}, text='')
        query, body = req
        r = client().call(self.endpoint, method=self.method, query=query, body=body,
                          tag=person.account.domain, headers=self.extra_headers or None)
        return _as_response(r)

    def _parse(self, batch: list[Person], response: Response) -> list[Find]:
        person = batch[0]
        body = response.body or {}
        email = None if body.get('_skipped') else _email_ok(self._email(body))
        if email:
            off = email.rsplit('@', 1)[1] != person.account.domain
            return [Find(person_id=person.ledger_id, vendor=self.name, verdict='found',
                         email=email, off_domain=off, credits=1)]
        return [Find(person_id=person.ledger_id, vendor=self.name, verdict='not_found',
                     detail='no linkedin url' if body.get('_skipped') else '')]


def _names(person: Person) -> tuple[str, str]:
    return split_name(person.first_name, person.last_name)


class TregKitt(TregFinder):
    name, endpoint = 'treg_kitt', 'trykitt.people.email.find'

    def _request(self, person):
        first, last = _names(person)
        body = {'fullName': f'{first} {last}'.strip(), 'domain': person.account.domain,
                'realtime': True}
        if person.linkedin and '/in/ACw' not in person.linkedin:
            body['linkedinStandardProfileURL'] = person.linkedin
        return None, body

    def _email(self, body):
        return body.get('email') if body.get('email') != 'no-results-found' else None


class TregQuickEnrich(TregFinder):
    name, endpoint, method = 'treg_quickenrich', 'quickenrich.people.email.find', 'GET'

    def _request(self, person):
        first, last = _names(person)
        q = {'company_url': person.account.domain, 'first_name': first, 'last_name': last}
        if person.linkedin and '/in/ACw' not in person.linkedin:
            q['linkedin_url'] = person.linkedin
        return q, None

    def _email(self, body):
        return (body.get('data') or {}).get('email') if isinstance(body.get('data'), dict) else None


class TregAiArk(TregFinder):
    name, endpoint = 'treg_aiark', 'aiark.people.email.find'

    def _request(self, person):
        if not person.linkedin:
            return None
        return None, {'url': person.linkedin}

    def _email(self, body):
        data = body.get('data') or {}
        for out in ((data.get('email') or {}).get('output') or []):
            if out.get('found') and str(out.get('status', '')).upper() in ('VALID', 'CATCH_ALL', 'CATCHALL'):
                return out.get('address')
        return None


class TregTomba(TregFinder):
    name, endpoint, method = 'treg_tomba', 'tomba.people.email.find', 'GET'

    def _request(self, person):
        first, last = _names(person)
        return {'domain': person.account.domain, 'first_name': first, 'last_name': last}, None

    def _email(self, body):
        return (body.get('data') or {}).get('email')


class TregDropleads(TregFinder):
    name, endpoint = 'treg_dropleads', 'dropleads.people.email.find'

    def _request(self, person):
        first, last = _names(person)
        return None, {'first_name': first, 'last_name': last, 'company_domain': person.account.domain}

    def _email(self, body):
        return body.get('email') if str(body.get('status', 'valid')).lower() != 'invalid' else None


class TregProspeo(TregFinder):
    name, endpoint = 'treg_prospeo', 'prospeo.people.email.find'

    def _request(self, person):
        first, last = _names(person)
        data = {'first_name': first, 'last_name': last, 'company_website': person.account.domain}
        if person.linkedin and '/in/ACw' not in person.linkedin:
            data = {'linkedin_url': person.linkedin}
        return None, {'only_verified_email': True, 'enrich_mobile': False,
                      'only_verified_mobile': False, 'data': data}

    def _email(self, body):
        email = ((body.get('person') or {}).get('email') or {})
        return email.get('email') if email.get('revealed') else None

    def _says_no_match(self, response):
        body = response.body if isinstance(response.body, dict) else {}
        return str(body.get('error_code') or '').upper() in ('NO_MATCH', 'NO_RESULTS')


class TregFindymail(TregFinder):
    name, endpoint = 'treg_findymail', 'findymail.search.name'

    def _request(self, person):
        first, last = _names(person)
        return None, {'name': f'{first} {last}'.strip(), 'domain': person.account.domain}

    def _email(self, body):
        contact = body.get('contact')
        return contact.get('email') if isinstance(contact, dict) else None


class TregMoltsets(TregFinder):
    name, endpoint = 'treg_moltsets', 'moltsets.people.email.find.name'

    def _request(self, person):
        first, last = _names(person)
        return None, {'first_name': first, 'last_name': last,
                      'company_domain': person.account.domain}

    def _email(self, body):
        if str(body.get('status', '')).lower() != 'ok':
            return None
        return (body.get('results') or {}).get('email')


class TregHunter(TregFinder):
    name, endpoint, method = 'treg_hunter', 'hunter.people.email.find', 'GET'

    def _request(self, person):
        first, last = _names(person)
        return {'domain': person.account.domain, 'first_name': first, 'last_name': last}, None

    def _email(self, body):
        return (body.get('data') or {}).get('email')


class TregRouted(TregFinder):
    """treg's own email waterfall (`treg.people.email.find`): treg picks the
    providers (own keys first, then cheapest per hit) and names the one that
    served. Settings from treg's own lead-gen skill: $0.05 ceiling per person,
    its verify step on, Exa excluded. Not in the treg arm's waterfall: run as
    its own lane so 'treg out of the box' is measured too."""
    name, endpoint = 'treg_routed', 'treg.people.email.find'
    extra_headers = {'X-Treg-Route-Max-Cost': '0.05', 'X-Treg-Route-Verify': 'true',
                     'X-Treg-Route-Exclude': 'exa'}

    def _request(self, person):
        first, last = _names(person)
        body = {'domain': person.account.domain, 'full_name': f'{first} {last}'.strip()}
        if person.linkedin and '/in/ACw' not in person.linkedin:
            body['linkedin_url'] = person.linkedin
        return None, body

    def _email(self, body):
        out = body.get('output') if isinstance(body.get('output'), dict) else body
        return out.get('email') if isinstance(out, dict) else None


VENDORS: dict[str, tuple[type[Finder], str]] = {
    cls.name: (cls, 'TREG_TOKEN') for cls in (
        TregKitt, TregQuickEnrich, TregAiArk, TregTomba, TregDropleads, TregProspeo,
        TregFindymail, TregMoltsets, TregHunter, TregRouted)
}


# ---------------------------------------------------------------- verifier


_KITT_TO_VULNV = {'valid': 'valid', 'valid-risky': 'valid', 'invalid': 'invalid'}


class TregVerifier:
    """Answers `run_actor(<verifier actor>, {'emails': [...]})` — the one call
    `verify.py` and `convention.probe_catch_all` make — through Kitt's
    verifier ($0.0015 a check, catch-all aware), returning vulnv-shaped rows
    (`{input_email, checked, status, error}`) so both stations read it
    unchanged. Kitt's 'valid-risky' (an identity it confirms on a server
    that accepts anything) reads as valid; the domain's own catch-all
    control (three garbage addresses through the same verifier) still
    decides whether the grade is Verified or Catch-all."""

    def __init__(self, treg: TregClient | None = None, workers: int = 8) -> None:
        self.treg = treg
        self.workers = workers
        self.raw: dict[str, dict] = {}

    def _one(self, email: str) -> tuple[dict, float]:
        r = (self.treg or client()).call('trykitt.people.email.verify', method='POST',
                                         body={'email': email, 'realtime': True},
                                         tag=email.rsplit('@', 1)[-1])
        body = r.body if isinstance(r.body, dict) else {}
        self.raw[email.lower()] = {'status': r.status, 'validity': body.get('validity'),
                                   'reason': body.get('reason')}
        status = _KITT_TO_VULNV.get(str(body.get('validity') or '').lower()) if r.ok else None
        row = {'input_email': email, 'email': email, 'checked': status is not None,
               'status': status, 'is_valid': status == 'valid', 'provider': 'kitt',
               'error': None if r.ok else f'http_{r.status}: {r.text[:120]}'}
        return row, r.cost_usd

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None) -> ApifyRun:
        emails = [e for e in (input.get('emails') or []) if e]
        if not emails:
            return ApifyRun(actor=actor, status='SUCCEEDED', items=[], usd=0.0)
        with ThreadPoolExecutor(max_workers=max(1, min(self.workers, len(emails)))) as pool:
            results = list(pool.map(self._one, emails))
        return ApifyRun(actor=actor, status='SUCCEEDED', items=[r for r, _ in results],
                        usd=round(sum(u for _, u in results), 6))
