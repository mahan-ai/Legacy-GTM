"""
tools/finder/finders.py — station 4: the three pay-on-found finder adapters
and the waterfall that walks them in price order.

Wire contracts and the common rules are the WP3 scope and
`context/research/contact-finder-input-compatibility-2026-09-11.md`, exactly:

1. Save as you go: `on_found(find)` fires the instant a paid find is
   parsed, before the next request — a killed run must never lose a credit
   already spent (Hunter's run lost before it wrote, e2e-tests.md §6).
2. Three consecutive credit/quota refusals stop that adapter for the run.
   Reset the counter on any non-refusal response. A refusal is recorded as
   `Find(verdict='refused')` and NEVER `finder:not_found` (Findymail's 826
   refused calls were counted as misses and the whole measurement was
   wrong: e2e-tests.md §6, leak #3) — `run_waterfall` is what decides the
   row's fate from there: a refusal falls through to the NEXT configured
   vendor exactly like a miss (a refusal means "we didn't get to try," not
   "we tried and missed"), and only lands as a terminal
   `finder:credits_exhausted` if no vendor in `finder_order` ever actually
   tries the row.
3. A transport failure or an unparseable body -> `Find(verdict='error')` ->
   `finder:vendor_error`, terminal for that row. A missing API key means
   the vendor is simply absent from `build_vendors`; `run_waterfall` skips
   that one rung (flags `finder:vendor_error` / `no_api_key`, keeps going)
   rather than aborting the whole waterfall — a row only stops
   `finder:vendor_error` / `no_api_key` if EVERY rung it reached was
   missing its key.
4. `off_domain` (email host != account domain) is kept, just flagged —
   68 of Prospeo's 179 finds in the bake-off were on an alternate corporate
   domain.

By the time a `Person` reaches this station its `account.domain` is already
a validated bare domain (roster.py stops a domain-less account itself,
`roster:no_domain`), so there is no `finder:no_domain` code here — a person
who arrives always has somewhere to search.

Imports nothing from `.apify`, `.convention`, `.verify` or `.roster` by
design: this station only ever sees a `Person` and returns `Find`s.
"""
from __future__ import annotations

from typing import Callable, Mapping

from .http import Response, Transport, urllib_transport
from .models import Find, Person, bare_domain, split_name

# A refusal is any of these statuses, or a body/text whose message names
# credits, quota or a limit (some vendors 200 a refusal with a message
# instead of using a 4xx status).
CREDIT_STATUSES = (402, 423, 429)
# 403 is ambiguous: Findymail's Cloudflare edge 403s a client it dislikes
# ("error code: 1010", 2026-09-15) and that is a transport problem, not an
# empty balance. A 403 counts as a refusal only when its body says so.
_MESSAGE_CHECKED_STATUSES = (403,)
_CREDIT_WORDS = ('credit', 'quota', 'limit')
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


def _is_refusal(response: Response) -> bool:
    if response.status == 0:
        return False  # a transport failure, handled separately as an error
    if response.status in CREDIT_STATUSES:
        return True
    if response.status in _MESSAGE_CHECKED_STATUSES and not isinstance(response.body, dict):
        return False  # a bare 403 (HTML, Cloudflare) is an error, never a refusal
    if isinstance(response.body, dict):
        # A parsed JSON object means we know its shape — read the credit
        # words only from the fields a refusal actually uses. NEVER fall
        # back to the raw `response.text` here: a success body's own data
        # (Findymail echoes `contact.domain`) can legitimately contain
        # 'limit' (Limitless Property Management, Unlimited Realty, ...)
        # and scanning the whole serialized body misreads that paid find
        # as a credit refusal — verified on `{'contact': {'domain':
        # 'limitlesspm.com', ...}}`.
        message = ''
        for key in ('message', 'error', 'reason', 'detail'):
            value = response.body.get(key)
            if isinstance(value, str):
                message += ' ' + value.lower()
        return any(word in message for word in _CREDIT_WORDS)
    # No parsed body to read a message field from (plain text, or
    # unparseable JSON) — the raw text is the only signal available, and
    # there's no echoed success payload it could be confused with.
    text = (response.text or '').lower()
    return any(word in text for word in _CREDIT_WORDS)


class Finder:
    """The interface all three adapters implement.

    The refusal-counting, save-as-you-go and error handling in `find()` is
    identical across vendors, so it lives here once; each adapter supplies
    only `_send` (build the request, one person or a batch) and `_parse`
    (the vendor's response shape -> a `Find` per person in that batch).
    """
    name: str = ''
    batch_size: int = 1

    def __init__(self, api_key: str, *, transport: Transport = urllib_transport):
        self.api_key = api_key
        self.transport = transport

    def find(self, people: list[Person], on_found: Callable[[Find], None]) -> list[Find]:
        results: list[Find] = []
        consecutive_refusals = 0
        index = 0
        total = len(people)
        while index < total:
            if consecutive_refusals >= _CONSECUTIVE_REFUSAL_LIMIT:
                for person in people[index:]:
                    results.append(self._refused(person))
                break
            batch = people[index:index + self.batch_size]
            try:
                response = self._send(batch)
            except Exception as error:  # an adapter's own bug never crashes the run
                for person in batch:
                    results.append(Find(person_id=person.ledger_id, vendor=self.name,
                                         verdict='error', detail=str(error)[:200]))
                consecutive_refusals = 0
                index += len(batch)
                continue

            if response.status == 0:
                for person in batch:
                    results.append(Find(
                        person_id=person.ledger_id, vendor=self.name, verdict='error',
                        detail=(response.text or 'transport_failure')[:200]))
                consecutive_refusals = 0
                index += len(batch)
                continue

            if _is_refusal(response):
                consecutive_refusals += 1
                for person in batch:
                    results.append(self._refused(person))
                index += len(batch)
                continue

            if response.body is None:
                for person in batch:
                    results.append(Find(person_id=person.ledger_id, vendor=self.name,
                                         verdict='error',
                                         detail=f'http_{response.status}: '
                                                f'{(response.text or "unparseable_body")[:80]}'))
                consecutive_refusals = 0
                index += len(batch)
                continue

            consecutive_refusals = 0
            finds = self._parse(batch, response)
            for find in finds:
                if find.verdict == 'found':
                    on_found(find)  # BEFORE the loop reaches the next request
                results.append(find)
            index += len(batch)
        return results

    def _refused(self, person: Person) -> Find:
        return Find(person_id=person.ledger_id, vendor=self.name,
                     verdict='refused', detail='credits_exhausted')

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


class Prospeo(Finder):
    """`POST /bulk-enrich-person` — 50 records per call.

    Response shape recorded in `e8_prospeo_raw.json`:
    `{error, total_cost, not_matched: [identifier…], invalid_datapoints: [],
    matched: [{identifier, person: {email: {status, revealed, email,
    verification_method}, linkedin_url, …}}]}`. `identifier` is
    `Person.ledger_id`, so the join back needs no name matching.
    """
    name = 'prospeo'
    batch_size = 50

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
            if person.account.linkedin:
                record['company_linkedin_url'] = person.account.linkedin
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

        # a row neither matched nor not_matched (a malformed response) still
        # gets a verdict — never silently drop it
        for person in batch:
            if person.ledger_id not in seen:
                finds.append(Find(person_id=person.ledger_id, vendor=self.name, verdict='not_found'))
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


_VENDOR_REGISTRY: dict[str, tuple[type[Finder], str]] = {
    'findymail': (Findymail, 'FINDYMAIL_API_KEY'),
    'prospeo': (Prospeo, 'PROSPEO_API_KEY'),
    'anymailfinder': (Anymailfinder, 'ANYMAILFINDER_API_KEY'),
}


def build_vendors(config: dict, env: Mapping[str, str], *,
                   transport: Transport = urllib_transport) -> list[Finder]:
    """Builds only the vendors whose key is present in `env`, in
    `config['finder_order']`. A missing key means the vendor is simply
    absent from the returned list — never a crash; `run_waterfall` is what
    stops anyone who reaches a missing rung with `finder:vendor_error`.
    """
    order = config.get('finder_order') or list(_VENDOR_REGISTRY.keys())
    vendors: list[Finder] = []
    for vendor_name in order:
        entry = _VENDOR_REGISTRY.get(vendor_name)
        if entry is None:
            continue
        cls, env_key = entry
        api_key = env.get(env_key)
        if not api_key:
            continue
        vendors.append(cls(api_key, transport=transport))
    return vendors


def run_waterfall(people: list[Person], stage, *, vendors: list[Finder],
                   on_found: Callable[[Find], None], budget,
                   config: dict) -> tuple[list[Person], list[Person]]:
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
    — misses are free on all three, so only found rows are charged.

    A `refused` verdict (credit/quota exhausted at THIS vendor) falls
    through to the next configured rung exactly like a miss — reasons.py's
    own note is the rule: a refusal means "we didn't get to try," so the
    row must get its chance at Prospeo/Anymailfinder rather than being
    terminated at rung 1 the moment Findymail's monthly credits run out.
    The refusal is recorded as a `finder:credits_exhausted` flag (never a
    stop) at the rung that refused, so it isn't lost.

    Per person, once every configured rung has been walked (or skipped) and
    nobody found them: a person who got at least one genuine `not_found`
    from an available vendor stops `finder:not_found`; one who was only
    ever refused (no vendor ever actually said "no") stops
    `finder:credits_exhausted`; one who never reached an available vendor
    at all (every rung it hit was missing its key) stops
    `finder:vendor_error` / `no_api_key`. Only the first of these three
    lands in the returned `not_found` list — the other two already have a
    definitive reason of their own, same as `error`/`budget_exceeded`.
    Everyone found carries `email`, `email_source`, a `finder:off_domain`
    flag when off-domain, then `pass_on` — a not-found person still reaches
    the hand-off CSV with a blank email (process rule 4: everyone found is
    written to Attio, with or without an email).
    """
    stage.arrive(people)

    found: list[Person] = []
    pending: list[Person] = list(people)
    attempted_ids: set[str] = set()  # got a genuine not_found from an available vendor
    refused_ids: set[str] = set()    # got a genuine refusal from an available vendor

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
                still_pending.append(person)  # vendor said nothing about this row: a miss, not a crash
                continue
            if find.verdict == 'found':
                person.email = find.email
                person.email_source = vendor.name
                if find.off_domain:
                    stage.flag(person, 'finder:off_domain')
                paid += 1
                found.append(person)
            elif find.verdict == 'refused':
                # NOT a stop: this rung is out of credits for this row, but
                # the next configured vendor hasn't been asked yet.
                stage.flag(person, 'finder:credits_exhausted', detail=vendor.name)
                refused_ids.add(person.ledger_id)
                still_pending.append(person)
            elif find.verdict == 'error':
                stage.stop(person, 'finder:vendor_error', detail=find.detail)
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
        else:
            # every rung this row ever reached was missing its key —
            # never actually tried by a single vendor.
            stage.stop(person, 'finder:vendor_error', detail='no_api_key')

    for person in found:
        stage.pass_on(person)

    return found, not_found
