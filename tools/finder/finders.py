"""
tools/finder/finders.py — station 4: the five pay-on-found finder adapters
(Findymail, Prospeo, Anymailfinder, then Icypeas and Enrow, which start a
search and poll it: `PollingFinder`) and the waterfall that walks them in
`finder_order`.

Wire contracts and the common rules are the WP3 scope and
`context/research/contact-finder-input-compatibility-2026-09-11.md`, exactly:

1. Save as you go: `on_found(find)` fires the instant a paid find is
   handled, on the calling thread — a killed run must never lose a credit
   already spent (Hunter's run lost before it wrote, e2e-tests.md §6).
   Findymail and Anymailfinder look up 8 people at a time (2026-10-16,
   per-vendor `max_concurrent` in config.json, 1 = one at a time): answers
   are handled in input order, and no more than `max_concurrent` calls are
   ever sent and not yet handled, so a kill can lose at most that many.
2. Three consecutive credit/quota refusals stop that adapter for the run:
   no new call is sent after the third (calls already in flight are still
   handled). Reset the counter on any non-refusal response. A 429 is the
   vendor's rate limit, never a refusal: `http.py` retries it, a call still
   throttled after that is an error, so the person moves to the next vendor
   and the stop is never tripped by throttling (2026-10-16: three 429s in a
   row used to switch a funded vendor off for the run). A refusal is recorded as
   `Find(verdict='refused')` and NEVER `finder:not_found` (Findymail's 826
   refused calls were counted as misses and the whole measurement was
   wrong: e2e-tests.md §6, leak #3) — `run_waterfall` is what decides the
   row's fate from there: a refusal falls through to the NEXT configured
   vendor exactly like a miss (a refusal means "we didn't get to try," not
   "we tried and missed"), and only lands as a terminal
   `finder:credits_exhausted` if no vendor in `finder_order` ever actually
   tries the row.
3. Only a vendor's ANSWER can be a miss. `classify` reads every response
   before an adapter parses it: a 2xx JSON object with no error in it is an
   answer (`_parse` decides found or not_found); anything else is a
   refusal (`refused`: a credit, quota or plan error) or an error
   (`error`: a transport failure, an unparseable body, any other non-2xx,
   or a 2xx body that says error), never `not_found` (2026-10-08: Prospeo
   documents INSUFFICIENT_CREDITS and INTERNAL_ERROR as HTTP 400 with
   `error: true`, and that body used to reach `_parse` and read as a miss
   for every person in the batch, which stamps `contact_checked_at` and
   locks them out of lookups for 30 days). An error falls through to the
   next rung exactly like a refusal (flag `finder:vendor_error`, detail the
   vendor and its answer); it stops the row only when no vendor ever
   answered it. A missing API key means the vendor is simply absent from
   `build_vendors`; `run_waterfall` skips that one rung (flags
   `finder:vendor_error` / `no_api_key`, keeps going) rather than aborting
   the whole waterfall. Every `Find` carries the HTTP status of the call
   that gave it (`http_status`), so the finds log and the contact report
   show what each vendor actually answered.
4. `off_domain` (email host != account domain) is kept, just flagged —
   68 of Prospeo's 179 finds in the bake-off were on an alternate corporate
   domain. Except abroad: when the find's country-code TLD differs from the
   account domain's (`foreign_find`, a generic TLD being no country), it is
   another company, flagged `finder:foreign_domain` and counted as that
   vendor's miss (audit 2026-10-10: ryangreer@mcgrath.com.au was sent for
   McGrath Property Group of Madison, WI). Never a name rule: that would
   drop real sister domains.

By the time a `Person` reaches this station its `account.domain` is already
a validated bare domain (roster.py stops a domain-less account itself,
`roster:no_domain`), so there is no `finder:no_domain` code here — a person
who arrives always has somewhere to search.

Imports nothing from `.apify`, `.convention`, `.verify` or `.roster` by
design: this station only ever sees a `Person` and returns `Find`s.
"""
from __future__ import annotations

import re
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Mapping
from urllib.parse import quote

from .http import Response, Transport, count_throttled, retry_after_seconds, urllib_transport
from .models import Find, Person, bare_domain, split_name

# A refusal is any of these statuses, or an error whose text names credits,
# a quota, a limit or the plan (some vendors 200 a refusal with a message
# instead of using a 4xx status; Prospeo answers 400 with
# `error_code: INSUFFICIENT_CREDITS`).
CREDIT_STATUSES = (402, 423)
# A rate limit is not a refusal (2026-10-16): a 429, or an error whose text
# says so (RATE_LIMITED, RateLimitExceededError, "Too Many Attempts.") is an
# error. The person moves to the next vendor, and the 3-refusal stop that
# switches a vendor off for the run never counts it.
THROTTLE_STATUS = 429
_THROTTLE_TEXT = re.compile(r'rate[\s_-]*limit|too[\s_-]*many[\s_-]*(?:requests|attempts|calls)'
                            r'|throttl')
# 403 is ambiguous: Findymail's Cloudflare edge 403s a client it dislikes
# ("error code: 1010", 2026-09-15) and that is a transport problem, not an
# empty balance. A 403 counts as a refusal only when its body says so.
_MESSAGE_CHECKED_STATUSES = (403,)
# Whole words of an error's text, split on anything not a letter, so
# INSUFFICIENT_CREDITS and upgrade_needed both read.
_CREDIT_WORDS = frozenset({'credit', 'credits', 'quota', 'quotas', 'limit', 'limits', 'limited',
                           'plan', 'upgrade', 'subscription', 'payment'})
# Where a vendor's error body names its error: Prospeo `error_code`,
# Findymail `error` or `message`, Anymailfinder `error` and `message`.
_ERROR_FIELDS = ('error_code', 'error', 'message', 'reason', 'detail')
_CONSECUTIVE_REFUSAL_LIMIT = 3


def _email_domain(email: str) -> str | None:
    """`bare_domain` in `.models` normalizes a domain-shaped value; it does
    not strip an email's local part first. This does that one extra step
    before handing off, so `bare_domain('jane@sub.Example.com')` and
    `bare_domain('example.com')` land on the same string for the
    off-domain comparison."""
    if not email or '@' not in email:
        return None
    return bare_domain(email.rsplit('@', 1)[1])


# Two-letter TLDs used as generic names, not as a country: a US firm on
# acme.us, acme.io or acme.co is not abroad.
GENERIC_CC_TLDS = frozenset({'us', 'io', 'co', 'ai', 'me', 'tv'})
# A registry's second level under a country code (.com.au, .co.uk, .co.nz,
# .org.uk): in front of one, even a generic-use code is a country (.com.co).
_SECOND_LEVELS = frozenset({'com', 'co', 'net', 'org', 'ac', 'gov', 'edu', 'ltd', 'plc'})


def country_of(domain: str | None) -> str | None:
    """The country code a domain's TLD names, or None for a generic TLD
    (.com, .net, .org, .us, .io...). The last label decides, so a
    second-level form names its country too: mcgrath.com.au -> 'au',
    acme.co.uk -> 'uk', acme.co.nz -> 'nz'."""
    labels = (domain or '').strip().lower().rstrip('.').split('.')
    code = labels[-1] if len(labels) >= 2 else ''
    if len(code) != 2 or not code.isalpha():
        return None
    if code in GENERIC_CC_TLDS and labels[-2] not in _SECOND_LEVELS:
        return None
    return code


def foreign_find(account_domain: str | None, email: str | None) -> str | None:
    """Why a find is another company's abroad, or None: its domain's country
    (`country_of`) differs from the account domain's. .com vs .com.au and
    .com vs .ca differ; .com vs .net do not (both generic). Only the country
    is compared, never the name, so a sister domain at home is kept."""
    host = _email_domain(email)
    if not host or not account_domain:
        return None
    theirs, ours = country_of(host), country_of(account_domain)
    if theirs == ours:
        return None
    return (f'{host} is {"." + theirs if theirs else "a generic TLD"}, the account '
            f'{account_domain} is {"." + ours if ours else "a generic TLD"}')


def _says_error(body: dict) -> bool:
    """A 2xx body that is an error anyway: Prospeo's `error: true` (with an
    `error_code`), an `error` string (Findymail documents a 200
    `{"error": "Not enough credits"}`), or `success: false` (Icypeas answers
    a bad request HTTP 200 `{"success": false, "validationErrors": [...]}`,
    api-doc.icypeas.com/how-works/validation-errors, read 2026-10-08).
    Prospeo's success carries `error: false`, which is not one."""
    error = body.get('error')
    return (error is True or (isinstance(error, str) and bool(error.strip()))
            or bool(body.get('error_code')) or body.get('success') is False)


def _error_text(body: dict) -> str:
    """What an error body says, read only from the fields a vendor names its
    error in. Never the whole serialized body: a success body's own data
    can contain 'limit' (Findymail echoes `contact.domain`: Limitless
    Property Management, Unlimited Realty, ...)."""
    parts = []
    for key in _ERROR_FIELDS:
        value = body.get(key)
        if isinstance(value, str) and value.strip():
            parts.append(value.strip())
    return ' '.join(parts)


def _names_credits(text: str) -> bool:
    return any(word in _CREDIT_WORDS for word in re.findall(r'[a-z]+', text.lower()))


def _says_throttled(text: str) -> bool:
    return bool(_THROTTLE_TEXT.search(text.lower()))


def classify(response: Response) -> tuple[str | None, str]:
    """How a vendor response reads, before any adapter parses it.

    `(None, '')`: the vendor answered (a 2xx JSON object with no error in
    it), and the adapter's `_parse` decides found or not_found. Otherwise
    `('refused', detail)` for a credit, quota or plan refusal
    (`CREDIT_STATUSES`, or an error whose text names one) and
    `('error', detail)` for everything else: a transport failure (status
    0), an unparseable body, a rate limit (a 429, or an error text saying
    so, unless the status is a credit one), any other non-2xx, a 2xx body
    that says error. A refusal or an error is never a `not_found`.
    `detail` is `http_<status>: <what the vendor said>`."""
    status = response.status
    if status == 0:
        return 'error', (response.text or 'transport_failure')[:200]
    body = response.body if isinstance(response.body, dict) else None
    if 200 <= status < 300 and body is not None and not _says_error(body):
        return None, ''
    raw = (response.text or '').strip()
    if body is not None:
        scanned = _error_text(body)
        said = scanned or raw
    else:
        # No parsed body (plain text, HTML, unparseable JSON): the raw text
        # is the only signal, except on a bare 403, which is Cloudflare's
        # page and is never read for credit words.
        scanned = '' if status in _MESSAGE_CHECKED_STATUSES else raw
        said = raw or 'unparseable body'
    detail = f'http_{status}: {said}'[:200]
    if status == THROTTLE_STATUS or (status not in CREDIT_STATUSES and _says_throttled(scanned)):
        return 'error', detail
    if status in CREDIT_STATUSES or _names_credits(scanned):
        return 'refused', detail
    return 'error', detail


def _positive_int(value, default: int = 1) -> int:
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return default


class Finder:
    """The interface every adapter implements.

    The refusal-counting, save-as-you-go and error handling in `find()` is
    identical across vendors, so it lives here once; each adapter supplies
    only `_send` (build the request, one person or a batch) and `_parse`
    (the vendor's response shape -> a `Find` per person in that batch).
    An adapter whose vendor puts a refusal or a failure INSIDE a 2xx answer
    (Icypeas: a search status) overrides `_classify` to read it after the
    shared `classify`. `settings` is the vendor's own block in config.json
    (`config['icypeas']`), empty for a vendor that has none; its
    `max_concurrent` (default 1) is how many calls `find()` keeps in flight.
    """
    name: str = ''
    batch_size: int = 1
    # On a 429 that `http.py`'s retries didn't clear, wait this long (or the
    # vendor's Retry-After, when shorter) for its window to reset and send
    # once more; 0 never waits (Prospeo: its per-minute limit, 60 s).
    throttle_reset_s: float = 0

    def __init__(self, api_key: str, *, transport: Transport = urllib_transport,
                 settings: Mapping | None = None):
        self.api_key = api_key
        self.transport = transport
        self.settings = dict(settings or {})
        self.max_concurrent = _positive_int(self.settings.get('max_concurrent'), 1)
        self.sleep = time.sleep      # injectable: tests never wait on a real clock

    def find(self, people: list[Person], on_found: Callable[[Find], None]) -> list[Find]:
        """One verdict per person, in input order. Up to `max_concurrent`
        calls run on worker threads; their answers are handled here, on the
        calling thread, in input order (`on_found` included), and a new call
        is sent only as an earlier one is handled. After three refusals in a
        row no new call is sent: the people never sent are `refused` without
        a call, the calls already in flight are handled as they come."""
        batches = [people[i:i + self.batch_size] for i in range(0, len(people), self.batch_size)]
        window = max(1, min(self.max_concurrent, len(batches)))
        pool = ThreadPoolExecutor(max_workers=window) if window > 1 else None
        queued: deque = deque()      # (batch, its future; None = call it here), input order
        results: list[Find] = []
        consecutive_refusals = 0
        stopped = False
        sent = 0
        try:
            while True:
                while not stopped and sent < len(batches) and len(queued) < window:
                    batch = batches[sent]
                    queued.append((batch, pool.submit(self._call, batch) if pool else None))
                    sent += 1
                if not queued:
                    break
                batch, future = queued.popleft()
                outcome = future.result() if future is not None else self._call(batch)
                if self._take(batch, outcome, results, on_found) == 'refused':
                    consecutive_refusals += 1
                    stopped = stopped or consecutive_refusals >= _CONSECUTIVE_REFUSAL_LIMIT
                else:
                    consecutive_refusals = 0
        finally:
            if pool is not None:
                pool.shutdown(wait=True)
        for batch in batches[sent:]:
            for person in batch:
                results.append(self._refused(person))
        return results

    def _call(self, batch: list[Person]) -> tuple[Response | None, str | None, str]:
        """Sends one batch and reads the answer: `(response, kind, detail)`,
        or `(None, 'error', <the exception>)` when the adapter raised (its
        own bug never crashes the run). Runs on a worker thread when
        `max_concurrent` > 1, so it touches nothing but the vendor."""
        try:
            response = self._send(batch)
            kind, detail = self._classify(response)
            if response.status == THROTTLE_STATUS and self.throttle_reset_s:
                first = response
                self.sleep(self._reset_wait(response))
                response = self._send(batch)
                kind, detail = self._classify(response)
                if response.status != THROTTLE_STATUS:
                    # C2: the wait got past it. `http.py` counted none of the
                    # first call's 429s (it ended on one): they, and the one
                    # the wait answered, are counted here.
                    count_throttled(self.name, (getattr(first, 'throttled', 0) or 0) + 1)
            if kind == 'error' and self._retryable(response):
                # a server error is asked once more before the batch
                # (up to 50 people at Prospeo) is given up on (bug
                # sweep 2026-10-09 #15: two INTERNAL_ERROR batches
                # left 100 people untried)
                response = self._send(batch)
                kind, detail = self._classify(response)
            return response, kind, detail
        except Exception as error:  # an adapter's own bug never crashes the run
            return None, 'error', str(error)[:200]

    def _reset_wait(self, response: Response) -> float:
        headers = getattr(response, 'headers', None) or {}
        asked = retry_after_seconds(headers.get('retry-after'))
        return self.throttle_reset_s if asked is None else min(asked, self.throttle_reset_s)

    def _take(self, batch: list[Person], outcome: tuple, results: list[Find],
              on_found: Callable[[Find], None]) -> str:
        """Records one call's verdict for every person in its batch, on the
        calling thread; returns 'refused' when it was a refusal (the
        3-in-a-row count), else what it was."""
        response, kind, detail = outcome
        if response is None:
            for person in batch:
                results.append(Find(person_id=person.ledger_id, vendor=self.name,
                                     verdict='error', detail=detail))
            return 'error'
        if kind is not None and self._says_no_match(response):
            # The vendor's documented "no match" answer, sent as an error
            # status: a real miss, not a failure to answer.
            for person in batch:
                results.append(Find(person_id=person.ledger_id, vendor=self.name,
                                     verdict='not_found', http_status=response.status))
            return 'not_found'
        if kind == 'refused':
            for person in batch:
                results.append(self._refused(person, detail, response.status))
            return 'refused'
        if kind == 'error':
            for person in batch:
                results.append(Find(person_id=person.ledger_id, vendor=self.name,
                                     verdict='error', detail=detail,
                                     http_status=response.status))
            return 'error'
        for find in self._parse(batch, response):
            find.http_status = response.status
            if find.verdict == 'found':
                on_found(find)  # BEFORE the next answer is handled
            results.append(find)
        return 'answer'

    def _refused(self, person: Person,
                 detail: str = 'not sent: the vendor refused 3 calls in a row',
                 status: int | None = None) -> Find:
        return Find(person_id=person.ledger_id, vendor=self.name,
                     verdict='refused', detail=detail, http_status=status)

    # Error codes a vendor uses to say "no match" (an answer), not to fail.
    miss_codes: frozenset[str] = frozenset()

    def _says_no_match(self, response: Response) -> bool:
        body = response.body if isinstance(response.body, dict) else {}
        return str(body.get('error_code') or '').upper() in self.miss_codes

    def _classify(self, response: Response) -> tuple[str | None, str]:
        return classify(response)

    def _retryable(self, response: Response) -> bool:
        """An error worth one more try: a 5xx, or Prospeo's documented
        `INTERNAL_ERROR` (sent as HTTP 400)."""
        body = response.body if isinstance(response.body, dict) else {}
        return response.status >= 500 or \
            str(body.get('error_code') or '').upper() == 'INTERNAL_ERROR'

    def _send(self, batch: list[Person]) -> Response:
        raise NotImplementedError

    def _parse(self, batch: list[Person], response: Response) -> list[Find]:
        raise NotImplementedError


class Findymail(Finder):
    """`POST /api/search/name` — one name string, one person per call."""
    name = 'findymail'
    batch_size = 1

    def _send(self, batch: list[Person]) -> Response:
        person = batch[0]
        first, last = split_name(person.first_name, person.last_name)
        body = {'name': f'{first} {last}'.strip(), 'domain': person.account.domain}
        headers = {'Authorization': f'Bearer {self.api_key}'}
        return self.transport('https://app.findymail.com/api/search/name', headers, body)

    def _parse(self, batch: list[Person], response: Response) -> list[Find]:
        person = batch[0]
        body = response.body or {}
        contact = body.get('contact') if isinstance(body, dict) else None
        email = contact.get('email') if isinstance(contact, dict) else None
        if email:
            off_domain = _email_domain(email) != person.account.domain
            return [Find(person_id=person.ledger_id, vendor=self.name, verdict='found',
                          email=email, off_domain=off_domain, credits=1)]
        return [Find(person_id=person.ledger_id, vendor=self.name, verdict='not_found')]


_COMPANY_PAGE = re.compile(r'linkedin\.com/company/([^/?#\s]+)', re.IGNORECASE)


def company_linkedin_for_prospeo(url: str | None) -> str | None:
    """The company LinkedIn URL Prospeo is sent, or None: only a name slug
    (linkedin.com/company/denizen-management), never a numbers-only id
    (linkedin.com/company/83172963). Prospeo rejects the whole bulk call
    over one numeric id with HTTP 400 INTERNAL_ERROR, so all 50 people in it
    went untried (oct14a-b4, 2026-10-14: landmarknational.com's numeric id,
    every Prospeo call in the batch); `company_website` still names the
    company."""
    match = _COMPANY_PAGE.search(url or '')
    if not match or match.group(1).isdigit():
        return None
    return url


class Prospeo(Finder):
    """`POST /bulk-enrich-person` — 50 records per call.

    Response shape recorded in `e8_prospeo_raw.json`:
    `{error, total_cost, not_matched: [identifier…], invalid_datapoints: [],
    matched: [{identifier, person: {email: {status, revealed, email,
    verification_method}, linkedin_url, …}}]}`. `identifier` is
    `Person.ledger_id`, so the join back needs no name matching.

    Its limit is per minute (Starter: 300 a minute, counted per person,
    prospeo.io/api-docs/rate-limits), so a 429 that `http.py`'s short
    retries didn't clear waits once for the minute to reset (up to 60 s, or
    its Retry-After) before the batch is sent again (2026-10-16).
    """
    name = 'prospeo'
    batch_size = 50
    throttle_reset_s = 60.0
    # Live 2026-10-08: a batch with no match comes back HTTP 400
    # `{"error": true, "error_code": "NO_MATCH"}`.
    miss_codes = frozenset({'NO_MATCH'})

    def _send(self, batch: list[Person]) -> Response:
        records = []
        for person in batch:
            first, last = split_name(person.first_name, person.last_name)
            record = {
                'identifier': person.ledger_id,
                'first_name': first,
                'last_name': last,
                # docs warn against company_name alone, and ~79% of older
                # Attio account names are just the domain string — never sent
                'company_website': person.account.domain,
            }
            company_linkedin = company_linkedin_for_prospeo(person.account.linkedin)
            if company_linkedin:
                record['company_linkedin_url'] = company_linkedin
            records.append(record)
        body = {'only_verified_email': True, 'data': records}
        headers = {'X-KEY': self.api_key}
        return self.transport('https://api.prospeo.io/bulk-enrich-person', headers, body)

    def _parse(self, batch: list[Person], response: Response) -> list[Find]:
        by_id = {person.ledger_id: person for person in batch}
        body = response.body or {}
        finds: list[Find] = []
        seen: set[str] = set()

        for identifier in body.get('not_matched') or []:
            if identifier not in by_id:
                continue
            finds.append(Find(person_id=identifier, vendor=self.name, verdict='not_found'))
            seen.add(identifier)

        for row in body.get('matched') or []:
            identifier = row.get('identifier')
            person = by_id.get(identifier)
            if person is None:
                continue
            info = row.get('person') or {}
            email_info = info.get('email') or {}
            linkedin_url = info.get('linkedin_url')
            if linkedin_url and not person.linkedin:
                # free backfill — never spend a resolve on a person Prospeo
                # already slugged
                person.linkedin = linkedin_url
            if email_info.get('status') == 'VERIFIED' and email_info.get('revealed') is True:
                email = email_info.get('email')
                off_domain = bool(email) and _email_domain(email) != person.account.domain
                finds.append(Find(person_id=identifier, vendor=self.name, verdict='found',
                                   email=email, off_domain=off_domain, credits=1))
            else:
                finds.append(Find(person_id=identifier, vendor=self.name, verdict='not_found'))
            seen.add(identifier)

        # A row neither matched nor not_matched still gets a verdict (never
        # silently dropped), but it is an error, not a miss: Prospeo did not
        # try a record in `invalid_datapoints`, and a record missing from
        # the response was never answered at all.
        invalid = set(body.get('invalid_datapoints') or [])
        for person in batch:
            if person.ledger_id not in seen:
                why = ('invalid_datapoints: Prospeo did not try the record'
                       if person.ledger_id in invalid else 'missing from the response')
                finds.append(Find(person_id=person.ledger_id, vendor=self.name, verdict='error',
                                  detail=f'http_{response.status}: {why}'))
        return finds


class Anymailfinder(Finder):
    """`POST /v5.1/find-email/person` — one person per call, no `Bearer`."""
    name = 'anymailfinder'
    batch_size = 1

    def _send(self, batch: list[Person]) -> Response:
        person = batch[0]
        first, last = split_name(person.first_name, person.last_name)
        body = {'first_name': first, 'last_name': last, 'domain': person.account.domain}
        headers = {'Authorization': self.api_key}
        return self.transport(
            'https://api.anymailfinder.com/v5.1/find-email/person', headers, body)

    def _parse(self, batch: list[Person], response: Response) -> list[Find]:
        person = batch[0]
        body = response.body or {}
        email = body.get('email')
        # v5.1 answers `email_status`; `validation` was v5.0's name. Reading
        # only `validation` threw away every v5.1 find (live 2026-10-08:
        # {"email": "juliasoniat@soniatrealty.com", "email_status": "valid"}
        # read as not_found).
        validation = str(body.get('email_status') or body.get('validation') or '').lower()
        # 'risky' is the catch-all-like state: recorded as found and left
        # for station 5 to grade, never as Verified here.
        if email and validation in ('valid', 'risky'):
            off_domain = _email_domain(email) != person.account.domain
            return [Find(person_id=person.ledger_id, vendor=self.name, verdict='found',
                          email=email, off_domain=off_domain, credits=1)]
        return [Find(person_id=person.ledger_id, vendor=self.name, verdict='not_found')]


class PollingFinder(Finder):
    """A vendor that answers a search later (Icypeas, Enrow): `_start` sends
    the search, then `_read` asks for it every `poll_interval_s` until its
    `_state` leaves `PENDING` or `poll_timeout_s` has passed. One person per
    call. Polling inside the run, never a webhook: it needs no public
    endpoint (Luka, 2026-10-08).

    The shared `classify` reads every answer first (a non-2xx or an error
    body). `_classify` then reads what the vendor put inside a 2xx: a start
    with no search id is an error; a search still pending at the timeout is
    an error, never a miss (the vendor has not answered yet); a state in
    `REFUSED` is a refusal; a state in `DONE` goes to `_parse`; any other
    state is an error.
    """
    batch_size = 1
    PENDING: frozenset[str] = frozenset()
    DONE: frozenset[str] = frozenset()
    REFUSED: frozenset[str] = frozenset()

    def __init__(self, api_key: str, *, transport: Transport = urllib_transport,
                 settings: Mapping | None = None):
        super().__init__(api_key, transport=transport, settings=settings)
        self.poll_interval_s = float(self.settings.get('poll_interval_s', 3))
        self.poll_timeout_s = float(self.settings.get('poll_timeout_s', 60))
        self.clock = time.monotonic
        # one search at a time whatever config says: `_search_id` and
        # `_started` below belong to the search in flight
        self.max_concurrent = 1
        self._search_id = ''         # the search in flight (one at a time)
        self._started: Response | None = None

    def _start(self, person: Person) -> Response:
        raise NotImplementedError

    def _id_of(self, started: Response) -> str:
        raise NotImplementedError

    def _read(self, search_id: str) -> Response:
        raise NotImplementedError

    def _state(self, response: Response) -> str:
        raise NotImplementedError

    def _retryable(self, response: Response) -> bool:
        # never: a second `_send` starts a second search, and the first may
        # already have been debited
        return False

    def _send(self, batch: list[Person]) -> Response:
        started = self._start(batch[0])
        self._started = started
        self._search_id = self._id_of(started) if classify(started)[0] is None else ''
        if not self._search_id:
            return started  # a refusal, an error or a start with no id: _classify reads it
        deadline = self.clock() + self.poll_timeout_s
        while True:
            self.sleep(self.poll_interval_s)
            response = self._read(self._search_id)
            if self._state(response) not in self.PENDING or self.clock() >= deadline:
                return response

    def _classify(self, response: Response) -> tuple[str | None, str]:
        kind, detail = classify(response)
        if kind is not None:
            return kind, detail
        head = f'http_{response.status}: '
        state = self._state(response)
        if not self._search_id:
            return 'error', f'{head}no search id in the start answer'
        if state in self.DONE:
            return None, ''
        if state in self.REFUSED:
            return 'refused', f'{head}{state}'
        if state in self.PENDING:
            return 'error', (f'{head}still {state} after {self.poll_timeout_s:g}s of polling, '
                             f'search {self._search_id}')
        return 'error', f'{head}search {state or "missing from the answer"}'


def _body(response: Response | None) -> dict:
    return response.body if response is not None and isinstance(response.body, dict) else {}


def _icypeas_item(response: Response) -> dict:
    """The one search item in an Icypeas answer: `item` in the start
    answer, `items[0]` in a read answer; `{}` when there is none."""
    body = _body(response)
    items = body.get('items')
    if isinstance(items, list):
        return items[0] if items and isinstance(items[0], dict) else {}
    item = body.get('item')
    return item if isinstance(item, dict) else {}


class Icypeas(PollingFinder):
    """`POST /email-search` starts one search; `POST /bulk-single-searchs/read`
    polls it. The key rides bare in `Authorization` (no `Bearer`), like
    Anymailfinder.

    Statuses (api-doc.icypeas.com/how-works/search_statuses, read
    2026-10-08): NONE / SCHEDULED / IN_PROGRESS are pending; FOUND / DEBITED
    a find (live 2026-10-08 answered FOUND, the getting-started example says
    DEBITED); NOT_FOUND / DEBITED_NOT_FOUND a miss; INSUFFICIENT_FUNDS a
    refusal; BAD_INPUT, ABORTED and anything unknown an error. A bad request
    is HTTP 200 `{"success": false, "validationErrors": [...]}`, which the
    shared `classify` reads as an error. The read route allows 30 calls a
    minute, so `poll_interval_s` stays at 2s or more.

    Billing is 1 credit per found email; misses are free. Every certainty
    (ultra_sure / very_sure / sure / probable) is recorded as found, like
    Anymailfinder's 'risky': station 5 grades the address, and a probable
    find is never Verified by itself. The certainty, the status and the
    search id go in `Find.detail`, because whether a probable find is
    charged is not documented.
    """
    name = 'icypeas'
    SEARCH_URL = 'https://app.icypeas.com/api/email-search'
    READ_URL = 'https://app.icypeas.com/api/bulk-single-searchs/read'
    PENDING = frozenset({'NONE', 'SCHEDULED', 'IN_PROGRESS'})
    FOUND = frozenset({'FOUND', 'DEBITED'})
    NOT_FOUND = frozenset({'NOT_FOUND', 'DEBITED_NOT_FOUND'})
    DONE = FOUND | NOT_FOUND
    REFUSED = frozenset({'INSUFFICIENT_FUNDS'})
    # best first; very_sure is the docs' other name for the 99% band
    CERTAINTIES = ('ultra_sure', 'very_sure', 'sure', 'probable')

    def _start(self, person: Person) -> Response:
        first, last = split_name(person.first_name, person.last_name)
        return self.transport(self.SEARCH_URL, {'Authorization': self.api_key}, {
            'firstname': first, 'lastname': last, 'domainOrCompany': person.account.domain})

    def _id_of(self, started: Response) -> str:
        return str(_icypeas_item(started).get('_id') or '')

    def _read(self, search_id: str) -> Response:
        return self.transport(self.READ_URL, {'Authorization': self.api_key}, {'id': search_id})

    def _state(self, response: Response) -> str:
        return str(_icypeas_item(response).get('status') or '').upper()

    def _parse(self, batch: list[Person], response: Response) -> list[Find]:
        person = batch[0]
        item = _icypeas_item(response)
        status = self._state(response)
        if status in self.NOT_FOUND:
            return [Find(person_id=person.ledger_id, vendor=self.name, verdict='not_found',
                          detail=status)]
        results = item.get('results') if isinstance(item.get('results'), dict) else {}
        emails = [e for e in results.get('emails') or [] if isinstance(e, dict) and e.get('email')]
        usable = [e for e in emails
                  if str(e.get('certainty') or '').lower() in self.CERTAINTIES]
        if not usable:
            given = ','.join(str(e.get('certainty')) for e in emails) or 'no email'
            return [Find(person_id=person.ledger_id, vendor=self.name, verdict='error',
                          detail=f'http_{response.status}: {status} without a usable email '
                                 f'({given}), search {self._search_id}'[:200])]
        best = min(usable, key=lambda e: self.CERTAINTIES.index(str(e['certainty']).lower()))
        email = best['email']
        certainty = str(best['certainty']).lower()
        off_domain = _email_domain(email) != person.account.domain
        return [Find(person_id=person.ledger_id, vendor=self.name, verdict='found',
                      email=email, off_domain=off_domain, credits=1,
                      detail=(f'{status} certainty={certainty} '
                              f'mx={best.get("mxProvider") or ""} search={self._search_id}'))]


class Enrow(PollingFinder):
    """`POST /email/find/single` starts one search (`{fullname,
    company_domain}`, answered `{"message", "id", "credits_used"}`);
    `GET /email/find/single?id=` reads it. The key rides in `x-api-key`.

    The answer is `qualification` (docs.enrow.io/status-codes, read
    2026-10-08): `valid` a find, `invalid` a miss, `ongoing` (HTTP 202)
    pending. The docs call it binary and say catch-all addresses are
    verified deterministically, so there is no risky band; a `risky` or
    `catch_all` answer, should one ever come, is recorded as found like
    Icypeas' probable, and station 5 grades it either way. Errors are
    `{"message"}` (400, 401, 429, 500; an unknown search id is a 500), and
    an empty balance on a single endpoint is 402 `{"reason": "Insufficient
    credits", "success": false}`: the shared `classify` reads all of them.

    Billing is 1 credit per found email; misses are free
    (docs.enrow.io/credits-billing). POSTs allow 10 a second; GETs are not
    rate limited. `GET /account/info` is a free balance read.
    """
    name = 'enrow'
    SEARCH_URL = 'https://api.enrow.io/email/find/single'
    PENDING = frozenset({'ongoing'})
    FOUND = frozenset({'valid', 'risky', 'catch_all'})
    NOT_FOUND = frozenset({'invalid'})
    DONE = FOUND | NOT_FOUND

    def _start(self, person: Person) -> Response:
        first, last = split_name(person.first_name, person.last_name)
        return self.transport(self.SEARCH_URL, {'x-api-key': self.api_key}, {
            'fullname': f'{first} {last}'.strip(), 'company_domain': person.account.domain})

    def _id_of(self, started: Response) -> str:
        return str(_body(started).get('id') or '')

    def _read(self, search_id: str) -> Response:
        return self.transport(f'{self.SEARCH_URL}?id={quote(search_id)}',
                              {'x-api-key': self.api_key}, None)

    def _state(self, response: Response) -> str:
        qualification = str(_body(response).get('qualification') or '').lower()
        return qualification or ('ongoing' if response.status == 202 else '')

    def _parse(self, batch: list[Person], response: Response) -> list[Find]:
        person = batch[0]
        qualification = self._state(response)
        email = _body(response).get('email')
        # live 2026-10-08: both the start and the read answer carry it
        credits_used = _body(response).get('credits_used',
                                           _body(self._started).get('credits_used'))
        if qualification in self.NOT_FOUND:
            return [Find(person_id=person.ledger_id, vendor=self.name, verdict='not_found',
                          detail=qualification)]
        if not email:
            return [Find(person_id=person.ledger_id, vendor=self.name, verdict='error',
                          detail=f'http_{response.status}: {qualification} without an email, '
                                 f'search {self._search_id}')]
        off_domain = _email_domain(email) != person.account.domain
        return [Find(person_id=person.ledger_id, vendor=self.name, verdict='found',
                      email=email, off_domain=off_domain, credits=1,
                      detail=(f'qualification={qualification} credits_used={credits_used} '
                              f'search={self._search_id}'))]


_VENDOR_REGISTRY: dict[str, tuple[type[Finder], str]] = {
    'findymail': (Findymail, 'FINDYMAIL_API_KEY'),
    'prospeo': (Prospeo, 'PROSPEO_API_KEY'),
    'anymailfinder': (Anymailfinder, 'ANYMAILFINDER_API_KEY'),
    'icypeas': (Icypeas, 'ICYPEAS_API_KEY'),
    'enrow': (Enrow, 'ENROW_API_KEY'),
}


def build_vendors(config: dict, env: Mapping[str, str], *,
                   transport: Transport = urllib_transport) -> list[Finder]:
    """Builds only the vendors whose key is present in `env`, in
    `config['finder_order']`. A missing key means the vendor is simply
    absent from the returned list — never a crash; `run_waterfall` skips
    that rung (flag `finder:vendor_error` / `no_api_key`). A vendor's own
    config block (`config['icypeas']`: poll interval and timeout;
    `config['findymail']`: `max_concurrent`) is handed to it as `settings`.
    """
    order = config.get('finder_order') or list(_VENDOR_REGISTRY.keys())
    vendors: list[Finder] = []
    for vendor_name in order:
        entry = _VENDOR_REGISTRY.get(vendor_name)
        if entry is None and vendor_name.startswith('treg_'):
            # treg-served finders (`treg_finders.py`), only when a run's
            # finder_order names them (the treg bake-off, 2026-10-13)
            from .treg_finders import VENDORS as _TREG_VENDORS
            entry = _TREG_VENDORS.get(vendor_name)
        if entry is None:
            continue
        cls, env_key = entry
        api_key = env.get(env_key)
        if not api_key:
            continue
        settings = config.get(vendor_name)
        vendors.append(cls(api_key, transport=transport,
                           settings=settings if isinstance(settings, dict) else None))
    return vendors


# Shared inboxes a vendor can hand back as a person's own address (bug sweep
# 2026-10-09 #17: info@bobschmitzproperties.com was re-verified as Bob's).
ROLE_WORDS = frozenset({'info', 'office', 'leasing', 'rent', 'admin', 'contact', 'hello',
                        'sales', 'support', 'management', 'frontdesk', 'team'})


def not_personal(first: str | None, last: str | None, email: str | None) -> str | None:
    """Why a vendor's find is not this person's own address, or None.

    Its local part (letters only) is a role word (`ROLE_WORDS`), or it holds
    no trace of the name: no name part of 3+ letters, no 2-letter part at
    its start or end, it does not start with the first name's first three
    letters (chris@ for Christopher), and it is not the initials (jd@).
    whisperhollow@bannerapartments.com came back for Marci Patton,
    Leasing Manager, and was queued (bug sweep 2026-10-09 #17)."""
    local = (email or '').split('@', 1)[0].lower()
    letters = re.sub(r'[^a-z]', '', local)
    if not letters:
        return f'no letters in {local}@'
    if letters in ROLE_WORDS:
        return f'shared inbox {local}@'
    first_parts = re.findall(r'[a-z]+', (first or '').lower())
    parts = first_parts + re.findall(r'[a-z]+', (last or '').lower())
    if not parts:
        return None  # no name to compare with: nothing to judge on
    if any(len(p) >= 3 and p in letters for p in parts):
        return None
    if any(len(p) == 2 and (letters.startswith(p) or letters.endswith(p)) for p in parts):
        return None
    if first_parts and len(first_parts[0]) >= 3 and letters.startswith(first_parts[0][:3]):
        return None
    initials = ''.join(p[0] for p in parts)
    if letters in (initials, initials[::-1]):
        return None
    return f'no trace of the name in {local}@'


def run_waterfall(people: list[Person], stage, *, vendors: list[Finder],
                   on_found: Callable[[Find], None], budget,
                   config: dict, calls: list | None = None,
                   screen: Callable[[Person, str], str | None] | None = None,
                   ) -> tuple[list[Person], list[Person]]:
    """`stage.arrive(people)` once, then walks `config['finder_order']` in
    order, passing only the still-unfound people to each next vendor.

    A rung configured but not built (`vendors_by_name` has no entry —
    usually a missing API key) is SKIPPED, not fatal: the whole point of a
    waterfall is that a miss (or an absent rung) costs nothing and only
    decides who gets paid — Findymail being undecided while Prospeo and
    Anymailfinder are funded must never stop those two from being tried.
    Every still-pending person is flagged `finder:vendor_error` /
    `no_api_key` for visibility and the loop moves to the next configured
    name.

    Before each vendor's batch: only as many people as
    `budget.would_exceed(f'{vendor.name}_find', n)` still affords are sent;
    the overflow stops `finder:budget_exceeded` (and when nobody fits, the
    loop breaks — unlike a missing vendor, an exhausted budget is a real
    reason to give up on every remaining rung, not just this one).
    After each batch: `budget.charge(f'{vendor.name}_find', n=<paid finds>)`
    — misses are free on all five, so only found rows are charged.

    A `refused` verdict (credit/quota exhausted at THIS vendor) falls
    through to the next configured rung exactly like a miss — reasons.py's
    own note is the rule: a refusal means "we didn't get to try," so the
    row must get its chance at Prospeo/Anymailfinder rather than being
    terminated at rung 1 the moment Findymail's monthly credits run out.
    The refusal is recorded as a `finder:credits_exhausted` flag (never a
    stop) at the rung that refused, so it isn't lost. An `error` verdict
    (the vendor never answered for the row: a transport failure, a non-2xx,
    an error body) falls through the same way, flagged `finder:vendor_error`
    with the vendor and its answer (2026-10-08; it used to stop the row at
    that rung). A transport failure after a vendor already charged for a
    find can mean a second vendor is paid for the same person; that is the
    price of not losing the row.

    Per person, once every configured rung has been walked (or skipped) and
    nobody found them: a person who got at least one genuine `not_found`
    from an available vendor stops `finder:not_found`; one who was only
    ever refused (no vendor ever actually said "no") stops
    `finder:credits_exhausted`; one who only ever got errors stops
    `finder:vendor_error` with the last one; one who never reached an
    available vendor at all (every rung it hit was missing its key) stops
    `finder:vendor_error` / `no_api_key`. Only the first of these lands in
    the returned `not_found` list, and only it means "looked up and
    missed" (the contact step stamps `contact_checked_at` on it alone).
    Everyone found carries `email`, `email_source`, a `finder:off_domain`
    flag when off-domain, then `pass_on` — a not-found person still reaches
    the hand-off CSV with a blank email (process rule 4: everyone found is
    written to Attio, with or without an email).

    `calls`, when given, gets one entry per vendor answer per person:
    `{person_id, vendor, http_status, verdict, detail}`, so a report can
    show what every vendor actually answered.

    `screen`, when given, reads every find before it is taken: a reason
    (`not_personal`'s, or the contact step's "vulnv just rejected this
    address") flags `finder:rejected_find` and the find counts as that
    vendor's miss, so the row goes on to the next rung (2026-10-09). The
    vendor still charged for it. A find with `credits` 0 (one read back
    from today's finds log, never paid again) is not charged to `budget`.
    A find abroad (`foreign_find`) is treated the same way on every
    caller, screen or not, flagged `finder:foreign_domain` (2026-10-12).
    """
    stage.arrive(people)

    found: list[Person] = []
    pending: list[Person] = list(people)
    attempted_ids: set[str] = set()  # got a genuine not_found from an available vendor
    refused_ids: set[str] = set()    # got a genuine refusal from an available vendor
    errored: dict[str, str] = {}     # person id -> the last vendor error it got

    vendors_by_name = {vendor.name: vendor for vendor in vendors}
    order = config.get('finder_order') or [vendor.name for vendor in vendors]

    for vendor_name in order:
        if not pending:
            break
        vendor = vendors_by_name.get(vendor_name)
        if vendor is None:
            # configured but not built (usually a missing key) — flag
            # everyone still waiting so the report shows this rung was
            # skipped, but keep them pending for the NEXT configured
            # vendor; never stop the whole waterfall over one absent rung.
            for person in pending:
                stage.flag(person, 'finder:vendor_error', detail='no_api_key')
            continue

        # Price only as many people as the budget affords and stop the rest,
        # never the whole list (2026-10-07: batch loop-oct07-b1 had 15 of 21
        # picks refused because the full list was priced against the cap).
        # Misses are free, so a sized batch never overspends.
        kind = f'{vendor.name}_find'
        affordable = len(pending)
        while affordable and budget.would_exceed(kind, affordable):
            affordable -= 1
        for person in pending[affordable:]:
            stage.stop(person, 'finder:budget_exceeded')
        pending = pending[:affordable]
        if not pending:
            break

        finds = vendor.find(pending, on_found)
        finds_by_person_id = {find.person_id: find for find in finds}
        paid = 0
        still_pending: list[Person] = []
        for person in pending:
            find = finds_by_person_id.get(person.ledger_id)
            if find is None:
                # the adapter gave no verdict for this row: it was never
                # answered, so it is an error, never a miss
                find = Find(person_id=person.ledger_id, vendor=vendor.name, verdict='error',
                            detail='no verdict from the adapter')
            foreign = (foreign_find(person.account.domain, find.email)
                       if find.verdict == 'found' else None)
            rejected = foreign or (screen(person, find.email or '')
                                   if find.verdict == 'found' and screen is not None else None)
            if calls is not None:
                calls.append({'person_id': person.ledger_id, 'vendor': vendor.name,
                              'http_status': find.http_status, 'verdict': find.verdict,
                              'detail': (f'rejected {find.email}: {rejected}' if rejected
                                         else find.detail)})
            if find.verdict == 'found' and find.credits:
                paid += 1
            if rejected:
                # not this person's own address (another company's abroad,
                # or the screen's reason): a miss at this rung
                stage.flag(person, 'finder:foreign_domain' if foreign else 'finder:rejected_find',
                           detail=f'{vendor.name} {find.email}: {rejected}'[:200])
                attempted_ids.add(person.ledger_id)
                still_pending.append(person)
            elif find.verdict == 'found':
                person.email = find.email
                person.email_source = vendor.name
                if find.off_domain:
                    stage.flag(person, 'finder:off_domain')
                found.append(person)
            elif find.verdict == 'refused':
                # NOT a stop: this rung is out of credits for this row, but
                # the next configured vendor hasn't been asked yet.
                stage.flag(person, 'finder:credits_exhausted',
                           detail=f'{vendor.name} {find.detail}'[:200])
                refused_ids.add(person.ledger_id)
                still_pending.append(person)
            elif find.verdict == 'error':
                # NOT a stop either: this vendor never answered for the row,
                # so the next configured vendor still gets its chance.
                detail = f'{vendor.name} {find.detail}'[:200]
                stage.flag(person, 'finder:vendor_error', detail=detail)
                errored[person.ledger_id] = detail
                still_pending.append(person)
            else:  # not_found
                attempted_ids.add(person.ledger_id)
                still_pending.append(person)
        budget.charge(f'{vendor.name}_find', n=paid)
        pending = still_pending

    not_found: list[Person] = []
    for person in pending:
        if person.ledger_id in attempted_ids:
            stage.stop(person, 'finder:not_found')
            not_found.append(person)
        elif person.ledger_id in refused_ids:
            stage.stop(person, 'finder:credits_exhausted')
        elif person.ledger_id in errored:
            stage.stop(person, 'finder:vendor_error', detail=errored[person.ledger_id])
        else:
            # every rung this row ever reached was missing its key —
            # never actually tried by a single vendor.
            stage.stop(person, 'finder:vendor_error', detail='no_api_key')

    for person in found:
        stage.pass_on(person)

    return found, not_found
