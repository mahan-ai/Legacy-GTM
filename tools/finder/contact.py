"""
tools/finder/contact.py — C4, the contact step: emails for picks only.

The planner picks one person per level per account from the people bank;
only then do we pay for an email. For each pick that has no Verified or
Catch-all address on file: the company's email convention (learned with
`convention.learn` when Attio holds none), then the finder waterfall in
`config.json` order, then the vulnv verifier graded against the
garbage-address catch-all control. A pick whose Verified or Catch-all
address on file was verified more than `STALE_DAYS` ago (or on no known
date) is not reused as found: pre-flight blocks a benched address that old
(`gate:stale_verification`), so the stored address is re-verified first, on
its own stage (`recheck`, the vulnv verifier only, no new finding). Still
sendable, it is written back with its fresh grade and `contact_checked_at`;
a grade equal to the one held is cleared first, because only a new value
entry moves its `active_from` to today. Rejected (`verify:invalid`), the
address is dropped and the pick falls through to the convention and the
waterfall like any other lookup; if that finds nothing, `Invalid` is still
written so the dead address is never re-checked again. At
most one catch-all address per account per cycle, because a catch-all
domain accepts anything and the planner caps such accounts at one send;
the slot is claimed at pick time, in file order, so a second pick at a
known catch-all account never pays for a lookup.

    python3 -m tools.finder.contact --picks PATH --label L [--apply]
        [--cap-usd N] [--fixtures DIR] [--no-report] [--today YYYY-MM-DD]

**Dry by default, and dry is not free.** Dry means no Attio writes and no
Campaign queue POSTs. The vendor lookups (vulnv, Findymail, Prospeo,
Anymailfinder, Icypeas, Enrow) still run in a real-mode dry run and still
cost money; use
`--fixtures DIR` for a zero-network run, or `--cap-usd 0` to stop every
paid call at the budget gate.

Every station is reused, never reimplemented: `convention.py`, `finders.py`
and `verify.py` run in `run.py`'s order on a `PickPerson`, whose ledger id
is the Attio person record id, so one id names the row across every stage
of this run (and joins Prospeo's identifier back). The stages:

    pick -> recheck -> convention -> finders -> verify -> outcome -> write -> queue

Every pick ends in exactly one outcome (`OUTCOMES`); the report lists the
failed ones under `replace` so the planner can pick the next-best person at
the same account and level. `api_error` means the lookup never completed:
nothing is written, so the next run retries it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import traceback
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import urlparse

from ..ingest import account_state
from ..ingest import report as report_mod
from ..ingest.attio import Attio, AttioError
from ..ingest.ledger import Ledger
from ..ingest.write import SENDABLE_VERIFICATION
from . import accounts as accounts_mod
from . import convention, finders, verify as verify_mod
from . import mxprobe as mxprobe_mod
from .apify import ApifyClient
from .budget import Budget
from .config import load as load_config
from .handoff import FindSink
from .http import Response, urllib_transport
from .models import Account, ApifyRun, Person, bare_domain, split_name
from .reasons import FLAGS as FINDER_FLAGS, REASONS as FINDER_REASONS

# ------------------------------------------------------------- vocabulary

OUTCOMES = ('found_verified', 'found_catch_all', 'not_found', 'invalid',
            'catch_all_cap', 'api_error')
CONTACT_STAGES = ('pick', 'recheck', 'convention', 'finders', 'verify', 'outcome', 'write',
                  'queue')

# Same window as the planner's C6 skip: a lookup that failed inside it is
# not paid for again.
RECHECK_DAYS = 30

# Same age as pre-flight's STALE_VERIFICATION_DAYS and the planner's
# BENCH_MAX_AGE_DAYS: an address verified longer ago than this is blocked
# at pre-flight, so reporting it as found would queue a person who is never
# sent. It is re-verified instead.
STALE_DAYS = 30

REASONS: dict[str, frozenset[str]] = {
    'pick': frozenset({
        'contact:setup_failed',      # an Attio read or a client could not be built
        'contact:no_person',         # the record id is not a person in Attio
        'contact:no_domain',         # no company, or the company has no usable domain
        'contact:no_name',           # first or last name blank: nothing to look up
        'contact:checked_recently',  # contact_checked_at within RECHECK_DAYS
        'contact:on_file',           # Verified/Catch-all email verified within STALE_DAYS
        'contact:catch_all_taken',   # the account's one catch-all slot is used this cycle
    }),
    # a stale on-file address re-verified (vulnv only): the verifier's own codes
    'recheck': FINDER_REASONS['verify'],
    'convention': FINDER_REASONS['convention'],
    'finders': FINDER_REASONS['finders'],
    'verify': FINDER_REASONS['verify'],
    'outcome': frozenset({
        'contact:not_found',         # every finder rung missed
        'contact:unverifiable',      # vulnv had nothing definite to say
        'contact:invalid',           # vulnv rejected the address
        'contact:catch_all_cap',     # a second catch-all address at one account
        'contact:email_taken',       # the address belongs to another Attio person
        'contact:api_error',         # a vendor or Attio call failed; retry next run
        'contact:budget_exceeded',   # the run's cap stopped the lookup; retry next run
    }),
    'write': frozenset({'contact:write_failed'}),
    'queue': frozenset({'contact:already_queued', 'contact:queue_failed'}),
}

FLAGS: dict[str, frozenset[str]] = {
    # the plan said needs_contact false, but the record holds no sendable
    # email, so it was looked up anyway
    'pick': frozenset({'contact:needs_contact_stale',
                       # a sendable address on file verified over STALE_DAYS
                       # ago (or on no known date): re-verified, not reused
                       'contact:stale_on_file',
                       # an address on file at the account's domain that was
                       # never verified (blank or Unknown grade: a team-page
                       # address banked by ingest): vulnv first, finders only
                       # if it is not valid
                       'contact:pending_on_file'}),
    # the re-verified address was rejected: it is dropped and the pick is
    # looked up through the convention and the waterfall instead
    'recheck': FINDER_FLAGS['verify'] | frozenset({'contact:recheck_fell_through'}),
    'convention': FINDER_FLAGS['convention'],
    'finders': FINDER_FLAGS['finders'],
    'verify': FINDER_FLAGS['verify'],
    'outcome': frozenset(),
    # the grade Attio already held was cleared and written again, so its
    # value entry (and `active_from`) is today's (`_same_grade`)
    'write': frozenset({'contact:grade_refreshed'}),
    'queue': frozenset(),
}

# `contact:on_file` and an outcome pass are graded by the verification
# itself (found_verified / found_catch_all), so they are not in this map.
REASON_TO_OUTCOME: dict[str, str] = {
    'contact:setup_failed': 'api_error',
    'contact:api_error': 'api_error',
    'contact:budget_exceeded': 'api_error',
    'contact:write_failed': 'api_error',
    'contact:no_person': 'not_found',
    'contact:no_domain': 'not_found',
    'contact:no_name': 'not_found',
    'contact:checked_recently': 'not_found',
    'contact:not_found': 'not_found',
    'contact:unverifiable': 'not_found',
    'contact:email_taken': 'not_found',
    'contact:invalid': 'invalid',
    'contact:catch_all_cap': 'catch_all_cap',
    'contact:catch_all_taken': 'catch_all_cap',
}

# What a failed lookup writes: the check date only, so the planner skips the
# person for RECHECK_DAYS instead of paying for the same miss again.
# `catch_all_cap` is not here: the lookup did not fail, the slot was taken,
# and a 30-day lockout would cost a good person the next cycle.
_CHECKED_ONLY = frozenset({'contact:not_found', 'contact:unverifiable', 'contact:email_taken',
                           'contact:no_domain', 'contact:no_name'})

# Station stop -> outcome code. A convention stop is never final (the row
# continues to finders), so only finders and verify stops decide a result.
_FINDER_TO_CONTACT = {
    'finder:not_found': 'contact:not_found',
    'finder:credits_exhausted': 'contact:api_error',
    'finder:vendor_error': 'contact:api_error',
    'finder:budget_exceeded': 'contact:budget_exceeded',
}
_VERIFY_TO_CONTACT = {
    'verify:invalid': 'contact:invalid',
    'verify:unknown': 'contact:unverifiable',
    'verify:error': 'contact:api_error',
    'verify:catch_all_probe_failed': 'contact:api_error',
    'verify:no_api_key': 'contact:api_error',
    'verify:budget_exceeded': 'contact:budget_exceeded',
}

PEOPLE = 'people'
COMPANIES = 'companies'
ENROLLMENTS = 'campaign_enrollments'


# ------------------------------------------------------------------ input


class PicksError(ValueError):
    """The picks file cannot be trusted as a list of distinct people."""


@dataclass
class Pick:
    record_id: str
    account_id: str | None
    level: str | None
    persona: str | None
    campaign_ids: list[str]
    needs_contact: bool = True
    raw: dict = field(default_factory=dict)

    @property
    def ledger_id(self) -> str:
        return self.record_id


def _as_bool(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ('true', '1', 'yes', 'y')
    return bool(value)


def _pick_from(item: dict, position: int) -> Pick:
    if not isinstance(item, dict):
        raise PicksError(f'pick {position} is not an object')
    record_id = str(item.get('record_id') or '').strip()
    if not record_id:
        raise PicksError(f'pick {position} has no record_id')
    # C3 says `campaign_ids` (exactly one); the planner's Pick serialises
    # `campaign_id`. Both shapes are read.
    ids = item.get('campaign_ids')
    if isinstance(ids, str):
        ids = [ids]
    if not isinstance(ids, list):
        ids = [item['campaign_id']] if item.get('campaign_id') else []
    return Pick(
        record_id=record_id,
        account_id=(str(item['account_id']).strip() or None) if item.get('account_id') else None,
        level=item.get('level'),
        persona=item.get('persona'),
        campaign_ids=[str(c) for c in ids if c not in (None, '')],
        needs_contact=_as_bool(item['needs_contact']) if 'needs_contact' in item else True,
        raw=dict(item),
    )


def parse_picks(items) -> list[Pick]:
    """A JSON list of picks, or a dict carrying one under `picks` (WP-C's
    file shape). Picks keep file order: the planner's best-first order is
    what decides who gets an account's one catch-all slot."""
    if isinstance(items, dict):
        items = items.get('picks')
    if not isinstance(items, list):
        raise PicksError('picks must be a JSON list or an object with a "picks" list')
    out: list[Pick] = []
    seen: set[str] = set()
    for position, item in enumerate(items, 1):
        pick = item if isinstance(item, Pick) else _pick_from(item, position)
        if pick.record_id in seen:
            raise PicksError(f'duplicate record_id {pick.record_id} (pick {position})')
        seen.add(pick.record_id)
        out.append(pick)
    return out


def load_picks(path: str) -> list[Pick]:
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError) as error:
        raise PicksError(f'cannot read {path}: {error}') from None
    return parse_picks(data)


# ------------------------------------------------------------ model shim


@dataclass
class PickPerson(Person):
    """A finder `Person` whose ledger id is the Attio record id, so the
    reused stations ledger the same id as every contact stage."""
    record_id: str = ''

    @property
    def ledger_id(self) -> str:
        return self.record_id


# --------------------------------------------------------- record helpers


def _values(record: dict | None) -> dict:
    return (record or {}).get('values') or {}


def _company_id(record: dict | None) -> str | None:
    for link in _values(record).get('company') or []:
        if link.get('target_record_id'):
            return link['target_record_id']
    return None


def _emails(record: dict | None) -> list[str]:
    return [e['email_address'] for e in _values(record).get('email_addresses') or []
            if e.get('email_address')]


def _on_file(record: dict) -> tuple[bool, str | None, str | None]:
    """(sendable, first email, verification). Sendable = an address plus a
    Verified or Catch-all verification, the only kind the queue may hold."""
    emails = _emails(record)
    verification = Attio.value(record, 'email_verification')
    return (bool(emails) and verification in SENDABLE_VERIFICATION,
            emails[0] if emails else None, verification)


def _name(record: dict) -> tuple[str, str]:
    entries = _values(record).get('name') or []
    entry = entries[0] if entries else {}
    first, last = entry.get('first_name'), entry.get('last_name')
    if not first and not last and entry.get('full_name'):
        parts = entry['full_name'].split()
        first, last = (parts[0], ' '.join(parts[1:])) if len(parts) > 1 else (parts[0], '')
    return split_name(first, last)


def _date(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _verification_age(record: dict, today: date) -> int | None:
    """Days since `email_verification` was set: the `active_from` of its
    value entry, the clock pre-flight and the planner both read (Attio has
    no verification-date field). None when there is no date to age."""
    entries = _values(record).get('email_verification') or []
    set_on = _date(entries[0].get('active_from')) if entries else None
    return (today - set_on).days if set_on else None


def _refs(record: dict, slug: str) -> list[str]:
    return [l['target_record_id'] for l in _values(record).get(slug) or []
            if l.get('target_record_id')]


def _account_from_company(record: dict) -> Account:
    """Built directly, not through `accounts._account_from_record`, which
    drops a company with no LinkedIn page; the contact step never needs
    one (the finders run on name + domain)."""
    domain = None
    for entry in _values(record).get('domains') or []:
        domain = bare_domain(entry.get('domain') if isinstance(entry, dict) else None)
        if domain:
            break
    return Account(
        record_id=Attio.record_id(record),
        name=Attio.value(record, 'name') or domain or '',
        domain=domain or '',
        linkedin=Attio.value(record, 'linkedin'),
        employee_range=Attio.value(record, 'employee_range'),
        sub_niche=Attio.options(record, 'sub_niche'),
        sweep_state=Attio.value(record, 'sweep_state'),
        catch_all=Attio.value(record, 'catch_all'),
        email_convention=Attio.value(record, 'email_convention'),
    )


def _catch_all_holders(people: list[dict], enrollments: list[dict], companies: dict[str, dict],
                       today: date) -> dict[str, set[str]]:
    """Per account, the people holding its one catch-all slot this cycle: a
    Catch-all address that is active in a sequence by pre-flight's own rule
    (`account_state.account_view`: an enrollment with activity inside the
    reply window), or one checked today and not sent yet. `contact_status`
    is never read: nothing moves it off 'In sequence' when a sequence ends
    without a reply, so it would hold the slot for ever."""
    people_at: dict[str, list[dict]] = {cid: [] for cid in companies}
    for person in people:
        for cid in _refs(person, 'company'):
            if cid in people_at:
                people_at[cid].append(person)
    enrollments_at: dict[str, list[dict]] = {cid: [] for cid in companies}
    for enrollment in enrollments:
        for cid in _refs(enrollment, 'company'):
            if cid in enrollments_at:
                enrollments_at[cid].append(enrollment)
    holders: dict[str, set[str]] = {}
    for cid, company in companies.items():
        view = account_state.account_view(company, people_at[cid], enrollments_at[cid], today=today)
        active = set(view.active_person_ids)
        for person in people_at[cid]:
            if Attio.value(person, 'email_verification') != 'Catch-all':
                continue
            rid = Attio.record_id(person)
            checked = _date(Attio.value(person, 'contact_checked_at'))
            if rid in active or checked == today:
                holders.setdefault(cid, set()).add(rid)
    return holders


def _other_holder(holders: dict[str, set[str]], account_id: str | None, rid: str) -> str | None:
    others = sorted((holders.get(account_id or '') or set()) - {rid})
    return others[0] if others else None


# --------------------------------------------------------- fixture fakes
#
# `--fixtures DIR` fakes live here, like run.py's FixtureAttio, because
# tools/finder/fixtures/ belongs to another package.

_GARBAGE_LOCAL = re.compile(r'^[a-z]{12}$')
FIXTURE_VENDOR_ENV = {'FINDYMAIL_API_KEY': 'fixture', 'PROSPEO_API_KEY': 'fixture',
                      'ANYMAILFINDER_API_KEY': 'fixture'}


def _load_json(path: str):
    with open(path) as f:
        return json.load(f)


class FixtureContactAttio:
    """Answers every read from `attio.json` (`people`, `companies`,
    `enrollments`, `queue`); `merge` only records."""

    def __init__(self, data: dict, *, dry_run: bool = True) -> None:
        self.dry_run = dry_run
        self._people = list(data.get('people') or [])
        self._companies = list(data.get('companies') or [])
        self._enrollments = list(data.get('enrollments') or [])
        self.queue_members = list(data.get('queue') or [])
        self.merge_calls: list[tuple[str, str, dict]] = []

    @classmethod
    def from_dir(cls, directory: str) -> 'FixtureContactAttio':
        return cls(_load_json(os.path.join(directory, 'attio.json')))

    def _objects(self, obj: str) -> list[dict]:
        return {PEOPLE: self._people, COMPANIES: self._companies,
                ENROLLMENTS: self._enrollments}.get(obj, [])

    def by_ids(self, obj: str, ids) -> dict[str, dict]:
        wanted = set(ids)
        return {Attio.record_id(r): r for r in self._objects(obj) if Attio.record_id(r) in wanted}

    def referencing(self, obj: str, attribute: str, ids, target_object: str = 'people') -> list[dict]:
        wanted = set(ids)
        return [r for r in self._objects(obj)
                if any(l.get('target_record_id') in wanted for l in _values(r).get(attribute) or [])]

    def resolve_by(self, obj: str, attribute: str, value: str) -> dict | None:
        want = (value or '').strip().lower()
        key = 'email_address' if attribute == 'email_addresses' else 'domain'
        for record in self._objects(obj):
            for entry in _values(record).get(attribute) or []:
                if str(entry.get(key) or '').strip().lower() == want:
                    return record
        return None

    def query(self, obj: str, filter: dict | None = None, limit: int = 500) -> list[dict]:
        return list(self._objects(obj))

    def merge(self, obj: str, record_id: str, values: dict) -> dict | None:
        self.merge_calls.append((obj, record_id, values))
        return None


class FixtureContactApify:
    """The verifier actor, answered from `vendors.json`: a real address from
    `verify`, a 12-letter garbage local from `garbage` by domain
    ('failed_run' fails the whole batched run), anything else 'invalid'."""

    def __init__(self, vendors: dict, config: dict) -> None:
        self._verify = {k.lower(): v for k, v in (vendors.get('verify') or {}).items()}
        self._garbage = {k.lower(): v for k, v in (vendors.get('garbage') or {}).items()}
        self._actor = config['apify']['verifier_actor']
        self.calls: list[tuple[str, dict]] = []

    def run_actor(self, actor: str, input: dict, *, timeout_s: int | None = None) -> ApifyRun:
        self.calls.append((actor, dict(input)))
        emails = input.get('emails') or []
        usd = round(0.002 * len(emails), 4)
        if actor != self._actor:
            return ApifyRun(actor=actor, status='ERROR', items=[], usd=0.0,
                            error=f'fixture: unknown actor {actor!r}')
        items = []
        for email in emails:
            address = (email or '').strip().lower()
            local, _, domain = address.partition('@')
            if address in self._verify:
                verdict = self._verify[address]
            elif _GARBAGE_LOCAL.match(local) and domain in self._garbage:
                verdict = self._garbage[domain]
            else:
                verdict = 'invalid'
            if verdict == 'failed_run':
                return ApifyRun(actor=actor, status='FAILED', items=[], usd=usd,
                                error='fixture: control run failed')
            if verdict == 'error':
                items.append({'input_email': email, 'checked': True, 'status': None,
                              'error': 'fixture probe error'})
            else:
                items.append({'input_email': email, 'checked': True, 'status': verdict,
                              'is_valid': verdict == 'valid', 'provider': 'fixture', 'error': None})
        return ApifyRun(actor=actor, status='SUCCEEDED', items=items, usd=usd)


def fixture_transport(vendors: dict):
    """The three finder vendors, answered from `vendors.json['finds']`
    keyed on '<first> <last>@<domain>' lowercased; a domain in
    `vendor_errors` reads as a transport failure."""
    finds = {vendor: {k.lower(): v for k, v in (table or {}).items()}
             for vendor, table in (vendors.get('finds') or {}).items()}
    errors = {d.lower() for d in vendors.get('vendor_errors') or []}

    def ok(body: dict) -> Response:
        return Response(status=200, body=body, text=json.dumps(body))

    def failed() -> Response:
        return Response(status=0, body=None, text='fixture transport failure')

    def transport(url: str, headers: dict, body: dict) -> Response:
        host = urlparse(url).netloc
        if host == 'app.findymail.com':
            domain = str(body.get('domain') or '').lower()
            if domain in errors:
                return failed()
            email = finds.get('findymail', {}).get(f"{body.get('name', '')}@{domain}".lower())
            return ok({'contact': {'email': email}} if email else {})
        if host == 'api.prospeo.io':
            records = body.get('data') or []
            if any(str(r.get('company_website') or '').lower() in errors for r in records):
                return failed()
            matched, not_matched = [], []
            for r in records:
                key = f"{r.get('first_name', '')} {r.get('last_name', '')}@{r.get('company_website', '')}"
                email = finds.get('prospeo', {}).get(key.lower())
                if email:
                    matched.append({'identifier': r['identifier'], 'person': {'email': {
                        'status': 'VERIFIED', 'revealed': True, 'email': email}}})
                else:
                    not_matched.append(r['identifier'])
            return ok({'error': False, 'matched': matched, 'not_matched': not_matched})
        if host == 'api.anymailfinder.com':
            domain = str(body.get('domain') or '').lower()
            if domain in errors:
                return failed()
            key = f"{body.get('first_name', '')} {body.get('last_name', '')}@{domain}".lower()
            email = finds.get('anymailfinder', {}).get(key)
            return ok({'email': email, 'email_status': 'valid'} if email else {})
        return Response(status=404, body=None, text=f'fixture: unknown host {host}')

    return transport


class FixtureQueue:
    """`Queue.enqueue`'s contract against a set: 'queued' | 'already_present'
    | 'failed' (ids in `fail`), with `last_error`. Records a POST only when
    not dry, like the real one."""

    def __init__(self, members=(), *, dry_run: bool = True, fail=()) -> None:
        self.members = set(members)
        self.dry_run = dry_run
        self.fail = set(fail)
        self.posts: list[str] = []
        self.last_error: str | None = None

    def enqueue(self, record_id: str) -> str:
        self.last_error = None
        if record_id in self.members:
            return 'already_present'
        if record_id in self.fail:
            self.last_error = 'fixture: queue write refused'
            return 'failed'
        if not self.dry_run:
            self.posts.append(record_id)
        self.members.add(record_id)
        return 'queued'


def _build_clients(fixtures_dir: str | None, cfg: dict, apply: bool):
    """(attio, apify, vendor_env, transport, queue): the one place that
    decides real versus fixture."""
    if fixtures_dir:
        attio = FixtureContactAttio.from_dir(fixtures_dir)
        vendors = _load_json(os.path.join(fixtures_dir, 'vendors.json'))
        return (attio, FixtureContactApify(vendors, cfg), dict(FIXTURE_VENDOR_ENV),
                fixture_transport(vendors), FixtureQueue(attio.queue_members))
    from ..ingest.queue import Queue  # lazy: only a real run needs the list client
    attio = Attio(dry_run=not apply)
    return attio, ApifyClient(), os.environ, urllib_transport, Queue(attio)


class _LazySink:
    """Save-as-you-go for paid finds, opened on the first find so a run
    that pays for nothing leaves no empty file behind."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._sink: FindSink | None = None

    def append(self, find) -> None:
        if self._sink is None:
            self._sink = FindSink(self.path)
        self._sink.append(find)

    def close(self) -> None:
        if self._sink is not None:
            self._sink.close()


# ---------------------------------------------------------------- stages


def _new_row(pick: Pick) -> dict:
    return {
        'record_id': pick.record_id, 'account_id': pick.account_id, 'domain': None,
        'level': pick.level, 'persona': pick.persona, 'campaign_ids': list(pick.campaign_ids),
        'needs_contact_in_plan': pick.needs_contact, 'outcome': None, 'reason': None,
        'detail': '', 'email': None, 'email_source': None, 'email_verification': None,
        'cost_usd_est': 0.0, 'writes': None, 'written': False, 'queue': None,
        'recheck_invalid': None,  # a stale on-file address vulnv rejected (it fell through)
        # every finder vendor's answer for this pick, in waterfall order:
        # {vendor, http_status, verdict, detail}
        'vendor_calls': [],
    }


def _stop(stage, row: dict, code: str, detail: str = '') -> None:
    stage.stop(row['record_id'], code, detail=detail)
    row['reason'], row['detail'] = code, detail


def _pick_stage(picks, stage, *, people, companies, accounts, holders, today: date,
                rows, recheck_days: int = RECHECK_DAYS,
                pending_ids: set[str] | None = None) -> list[PickPerson]:
    """First match wins, in the order the contract lists. Returns the picks
    that go on, in file order: a lookup (no email yet) or a re-check (a
    stale sendable address, preset on the person, for the `recheck` stage's
    verifier first; rejected there, it falls through to a lookup).

    The account's one catch-all slot is claimed here, before anything is
    paid, in file order: by a fresh Catch-all on file, by a re-check at a
    catch-all account or of a Catch-all address, and by the first lookup at
    an account already known catch_all=Yes. A later pick at that account
    stops `contact:catch_all_taken`.

    A pick with an unverified address on file at its account's domain
    (`_pending_on_file`, a team-page address) goes on preset like a
    re-check, its id added to `pending_ids`."""
    pending_ids = pending_ids if pending_ids is not None else set()
    stage.arrive([p.record_id for p in picks])
    passed: list[PickPerson] = []
    for pick in picks:
        rid, row = pick.record_id, rows[pick.record_id]
        record = people.get(rid)
        if record is None:
            _stop(stage, row, 'contact:no_person', 'no such person in Attio')
            continue
        account_id = pick.account_id or _company_id(record)
        row['account_id'] = account_id
        account = accounts.get(account_id or '')
        sendable, email, verification = _on_file(record)
        if not sendable and not pick.needs_contact:
            stage.flag(rid, 'contact:needs_contact_stale',
                       detail=f'verification {verification or "blank"}')
        if account is None or not account.domain:
            detail = ('no company on the person' if not account_id else
                      f'company {account_id} not found' if account_id not in companies else
                      'company has no usable domain')
            _stop(stage, row, 'contact:no_domain', detail)
            continue
        row['domain'] = account.domain
        first, last = _name(record)
        fresh = False
        pending = False
        if sendable:
            row.update(email=email, email_source='on_file', email_verification=verification)
            age = _verification_age(record, today)
            fresh = age is not None and age <= STALE_DAYS
            if not fresh:
                stage.flag(rid, 'contact:stale_on_file',
                           detail=f'{verification} set {age} days ago' if age is not None
                           else f'{verification} with no date')
            claims = verification == 'Catch-all' or (not fresh and account.catch_all == 'Yes')
        else:
            if not first or not last:
                _stop(stage, row, 'contact:no_name', f'first {first!r} last {last!r}')
                continue
            checked = _date(Attio.value(record, 'contact_checked_at'))
            if checked is not None and (today - checked).days < recheck_days:
                _stop(stage, row, 'contact:checked_recently', checked.isoformat())
                continue
            claims = account.catch_all == 'Yes'
            pending = _pending_on_file(email, verification, account)
        holder = _other_holder(holders, account_id, rid) if claims else None
        if holder:
            _stop(stage, row, 'contact:catch_all_taken', f'held by {holder}')
            continue
        if claims:
            holders.setdefault(account_id, set()).add(rid)
        if fresh:
            _stop(stage, row, 'contact:on_file', verification)
            continue
        stage.pass_on(rid)
        person = PickPerson(account=account, first_name=first, last_name=last,
                            job_title=Attio.value(record, 'job_title'), record_id=rid)
        if sendable:
            person.email, person.email_source = email, 'on_file'
        elif pending:
            # verified on the `recheck` stage (vulnv, $0.002) before any
            # paid finder: valid is used, anything else falls through
            person.email, person.email_source = email, 'on_file'
            pending_ids.add(rid)
            row.update(email=email, email_source='on_file', email_verification=verification)
            stage.flag(rid, 'contact:pending_on_file',
                       detail=f'{email} ({verification or "no grade"})')
        passed.append(person)
    return passed


# Grades an address on file can hold and still be worth one vulnv check
# before a paid lookup: none yet, or the `Unknown` a team-page address is
# banked with (tools/ingest/site_emails.py). Invalid and Risky are not.
PENDING_GRADES = (None, 'Unknown')


def _pending_on_file(email: str | None, verification: str | None, account: Account) -> bool:
    """An unverified address on file at the account's own domain."""
    if not email or verification not in PENDING_GRADES or '@' not in email:
        return False
    host = bare_domain(email.rsplit('@', 1)[1]) or ''
    domain = account.domain or ''
    return bool(domain) and (host == domain or host.endswith('.' + domain))


def _is_recheck(person: PickPerson) -> bool:
    return person.email_source == 'on_file'


def _lookup_result(rid: str, *, finder_stops: dict, verify_stops: dict,
                   verify_passed: set[str], station_error: str | None) -> tuple[str | None, str]:
    """(code, detail): `None` code means found (the grade is on the person)."""
    if rid in verify_passed:
        return None, ''
    if rid in verify_stops:
        stop = verify_stops[rid]
        if stop['reason'] == 'verify:catch_all':
            return None, ''
        return _VERIFY_TO_CONTACT.get(stop['reason'], 'contact:api_error'), \
            f"{stop['reason']} {stop['detail']}".strip()
    if rid in finder_stops:
        stop = finder_stops[rid]
        return _FINDER_TO_CONTACT.get(stop['reason'], 'contact:api_error'), \
            f"{stop['reason']} {stop['detail']}".strip()
    return 'contact:api_error', station_error or 'no lookup result'


def _outcome_stage(passed, stage, *, ledger, verified, station_error, attio, holders, rows,
                   fallthrough: frozenset[str] = frozenset()):
    """Grade every lookup, in pick order: the first catch-all address at an
    account wins its slot, and an address another Attio person already owns
    is never written (Attio email addresses are unique).

    A re-check is graded by the `recheck` stage, unless it fell through
    (`fallthrough`): then its lookup's own convention/finders/verify result
    decides, exactly as for any other lookup. `verified` holds both the
    re-checks the recheck stage passed and the main verify's passes."""
    stage.arrive([p.record_id for p in passed])
    finder_stops = {s['id']: s for s in ledger.stage('finders').to_dict()['stopped']}
    verify_stops = {s['id']: s for s in ledger.stage('recheck').to_dict()['stopped']
                    if s['id'] not in fallthrough}
    verify_stops.update({s['id']: s for s in ledger.stage('verify').to_dict()['stopped']})
    verify_passed = {p.record_id for p in verified}
    claimed: dict[str, str] = {}
    found: list[PickPerson] = []
    for person in passed:
        rid, row = person.record_id, rows[person.record_id]
        row.update(email=person.email, email_source=person.email_source,
                   email_verification=person.email_verification)
        code, detail = _lookup_result(rid, finder_stops=finder_stops, verify_stops=verify_stops,
                                      verify_passed=verify_passed, station_error=station_error)
        if code:
            _stop(stage, row, code, detail)
            continue
        address = (person.email or '').strip().lower()
        if address in claimed:
            _stop(stage, row, 'contact:email_taken', f'{address} also found for {claimed[address]}')
            continue
        try:
            owner = attio.resolve_by(PEOPLE, 'email_addresses', address)
        except AttioError as error:
            _stop(stage, row, 'contact:api_error', f'email lookup failed: {str(error)[:160]}')
            continue
        if owner is not None and Attio.record_id(owner) != rid:
            _stop(stage, row, 'contact:email_taken', f'{address} is on {Attio.record_id(owner)}')
            continue
        claimed[address] = rid
        account_id = row['account_id']
        holder = _other_holder(holders, account_id, rid)
        if person.email_verification == 'Catch-all' and holder:
            _stop(stage, row, 'contact:catch_all_cap', f'held by {holder}')
            continue
        if person.email_verification == 'Catch-all':
            holders.setdefault(account_id, set()).add(rid)
        stage.pass_on(rid)
        row['reason'], row['detail'] = 'found', ''
        found.append(person)
    return found


def _company_facts(attio, passed, found, probed: dict, *, apply: bool) -> tuple[list, dict]:
    """As run.py: a convention learned from this run's Verified finds for an
    account without one, and the probed catch-all (never 'Error', which
    Attio's field cannot hold). Dry run records the fields as skipped."""
    pairs: dict[str, list[tuple[str, str, str]]] = {}
    for p in found:
        if p.email_verification == 'Verified':
            pairs.setdefault(p.account.domain, []).append((p.first_name, p.last_name, p.email or ''))
    writes: list[dict] = []
    learned: dict[str, str] = {}
    seen: set[str] = set()
    for account in (p.account for p in passed):
        if account.record_id in seen:
            continue
        seen.add(account.record_id)
        known = pairs.get(account.domain)
        pattern = convention.learn(account.domain, known) if known and not account.email_convention else None
        catch_all = probed.get(account.domain)
        catch_all = None if catch_all == 'Error' else catch_all
        if not (pattern or catch_all):
            continue
        if pattern:
            learned[account.domain] = pattern
        fields = [k for k, v in (('email_convention', pattern), ('catch_all', catch_all)) if v]
        if not apply:
            result = {'written': [], 'skipped': fields}
        else:
            try:
                result = accounts_mod.write_company_facts(
                    attio, account, email_convention=pattern, catch_all=catch_all)
            except AttioError as error:
                result = {'written': [], 'skipped': [], 'error': str(error)[:200]}
        writes.append({'domain': account.domain, 'record_id': account.record_id,
                       'email_convention': pattern, 'catch_all': catch_all, **result})
    return writes, learned


def _planned_write(row: dict, record: dict | None, today: str) -> dict | None:
    """What this pick writes to its person. A found address goes first in
    the full list (PUT by id replaces the multiselect; dispatch sends to
    the first entry). A re-checked address is already on the record, so only
    its new grade and the check date are written. Never `name`, never
    `create`."""
    reason = row['reason']
    dead = (row.get('recheck_invalid') or '').strip().lower()
    if reason == 'found' and row['email_source'] == 'on_file':
        return {'email_verification': row['email_verification'], 'contact_checked_at': today}
    if reason == 'found':
        new = row['email']
        # a re-checked address vulnv just rejected is dropped from the list
        drop = {new.strip().lower(), dead}
        rest = [e for e in _emails(record) if e.strip().lower() not in drop]
        return {'email_addresses': [new] + rest, 'email_verification': row['email_verification'],
                'contact_checked_at': today}
    if reason == 'contact:invalid':
        return {'contact_checked_at': today, 'email_verification': 'Invalid'}
    values = {'contact_checked_at': today} if reason in _CHECKED_ONLY else None
    if dead:
        # The re-verify DID complete: the on-file address is Invalid whatever
        # the fall-through lookup did, so the stale grade is never re-checked
        # again. An api_error lookup writes no check date (retry next run).
        values = {**(values or {}), 'email_verification': 'Invalid'}
    return values


def _same_grade(row: dict, record: dict | None, values: dict) -> bool:
    """True when a grade the verifier gave this run is the one Attio already
    holds. Attio keeps a select's value entry when it is written the option
    it holds (PUT or PATCH, probed live 2026-10-08), so `active_from`, the
    date pre-flight and the planner age a grade by, would not move and the
    pick would be held `gate:stale_verification`. Only a `found` pick was
    re-graded today; nothing else is ever re-dated."""
    grade = values.get('email_verification')
    return (row['reason'] == 'found' and grade is not None
            and grade == Attio.value(record or {}, 'email_verification'))


def _write_stage(picks, stage, *, attio, people, rows, today: str, apply: bool) -> set[str]:
    planned = [(p.record_id, _planned_write(rows[p.record_id], people.get(p.record_id), today))
               for p in picks]
    planned = [(rid, values) for rid, values in planned if values]
    stage.arrive([rid for rid, _ in planned])
    ok: set[str] = set()
    for rid, values in planned:
        row = rows[rid]
        row['writes'] = values
        refresh = _same_grade(row, people.get(rid), values)
        if refresh:
            stage.flag(rid, 'contact:grade_refreshed',
                       detail=f"{values['email_verification']} cleared, then written again")
        if apply:
            cleared = False
            try:
                if refresh:
                    # only a new value entry carries today's active_from
                    attio.merge(PEOPLE, rid, {'email_verification': []})
                    cleared = True
                attio.merge(PEOPLE, rid, values)
            except AttioError as error:
                detail = str(error)[:200] + ('; email_verification left blank' if cleared else '')
                stage.stop(rid, 'contact:write_failed', detail=detail)
                row['detail'] = f"{row['detail']}; write failed: {detail}".lstrip('; ')
                if row['reason'] == 'found':
                    # The address never reached Attio: retry next run.
                    row['reason'] = 'contact:write_failed'
                continue
            row['written'] = not getattr(attio, 'dry_run', False)
        stage.pass_on(rid)
        ok.add(rid)
    return ok


def _queue_stage(picks, stage, *, queue, rows, written_ok: set[str]) -> None:
    targets = [p.record_id for p in picks
               if rows[p.record_id]['reason'] == 'contact:on_file'
               or (rows[p.record_id]['reason'] == 'found' and p.record_id in written_ok)]
    stage.arrive(targets)
    for rid in targets:
        try:
            result = queue.enqueue(rid)
            error = getattr(queue, 'last_error', None)
        except Exception as exc:  # a list read failing must not lose the report
            result, error = 'failed', str(exc)[:160]
        rows[rid]['queue'] = result
        if result == 'queued':
            stage.pass_on(rid)
        elif result == 'already_present':
            stage.stop(rid, 'contact:already_queued')
        else:
            stage.stop(rid, 'contact:queue_failed', detail=error or result)


def _outcome_of(row: dict) -> str:
    if row['reason'] in ('found', 'contact:on_file'):
        return 'found_verified' if row['email_verification'] == 'Verified' else 'found_catch_all'
    return REASON_TO_OUTCOME.get(row['reason'], 'api_error')


def _attribute_costs(passed, *, ledger, with_email, found, rechecks, probed, unit: dict,
                     rows) -> None:
    """Each pick's share of the spend, at unit cost: its convention verify,
    the finder rung that paid, its final verify (a re-check's only one), and
    a domain's three control checks charged to the first pick at that
    domain."""
    conv = ledger.stage('convention').to_dict()
    skipped_verify = {f['id'] for f in conv['flags'] if f['reason'] == 'convention:catch_all_domain'}
    conv_verified = {p.record_id for p in with_email if p.record_id not in skipped_verify}
    conv_verified |= {s['id'] for s in conv['stopped'] if s['reason'] == 'convention:not_verified'}
    verify_stage = ledger.stage('verify').to_dict()
    unpaid = {s['id'] for s in verify_stage['stopped'] if s['reason'] == 'verify:budget_exceeded'}
    final = {p.record_id for p in list(with_email) + list(found)} - unpaid
    recheck_unpaid = {s['id'] for s in ledger.stage('recheck').to_dict()['stopped']
                      if s['reason'] == 'verify:budget_exceeded'}
    rechecked = {p.record_id for p in rechecks} - recheck_unpaid
    payer = {p.record_id: p.email_source for p in found}
    controlled: set[str] = set()
    for person in passed:
        rid, cost = person.record_id, 0.0
        if rid in conv_verified:
            cost += unit.get('verify', 0.0)
        if payer.get(rid):
            cost += unit.get(f'{payer[rid]}_find', 0.0)
        if rid in final:
            cost += unit.get('verify', 0.0)
        if rid in rechecked:
            cost += unit.get('verify', 0.0)
        domain = person.account.domain
        if domain in probed and domain not in controlled:
            controlled.add(domain)
            cost += convention.CONTROL_LOCALS * unit.get('catch_all_probe', 0.0)
        rows[rid]['cost_usd_est'] = round(cost, 6)


# ------------------------------------------------------------------- run


def run_contact(*, picks, apply: bool, label: str = 'batch', cap_usd: float | None = None,
                attio=None, apify=None, vendor_env=None, transport=None, queue=None,
                today: str | None = None, fixtures_dir: str | None = None,
                runs_directory: str | None = None, no_report: bool = False,
                config: dict | None = None, retry_failed: bool = False,
                mx_probe=None) -> tuple[int, dict]:
    """The contact step end to end; returns `(exit_code, report)`.

    `picks` is a path to the planner's contact.json or an in-memory list.
    Injected clients win over built ones (tests inject fakes and never
    touch the network). Exit 0 only when every stage balances and the
    report is written."""
    started = report_mod.now_iso()
    cfg = config or load_config()
    today_s = today or date.today().isoformat()
    budget = Budget(cfg['usd_per_run'] if cap_usd is None else cap_usd, cfg['unit_cost_usd'])
    ledger = Ledger('finder-contact', REASONS, FLAGS)
    for name in CONTACT_STAGES:
        ledger.stage(name)
    directory = runs_directory if runs_directory is not None else report_mod.runs_dir('finder')
    picks_file = picks if isinstance(picks, str) else None
    base = {'picks_file': picks_file, 'today': today_s}

    def finish(extra: dict, cost: dict, error: bool = False) -> tuple[int, dict]:
        args = dict(tool='finder', label=f'{label}-contact', ledger=ledger, started=started,
                    ended=report_mod.now_iso(), cost=cost, applied=apply, extra=extra)
        path, report = None, report_mod.build_report(**args)
        if not no_report:
            path, report = report_mod.write_report(directory=directory, **args)
        print(ledger.render())
        ok = ledger.balanced() and (no_report or path is not None) and not error
        return (0 if ok else 1), report

    try:
        pick_list = load_picks(picks) if isinstance(picks, str) else parse_picks(list(picks))
    except PicksError as error:
        print(f'[contact] picks file rejected: {error}', file=sys.stderr)
        return finish({**base, 'error': str(error), 'rows': [],
                       'outcome_counts': {o: 0 for o in OUTCOMES}, 'replace': []},
                      {'total_usd': 0.0}, error=True)

    rows = {p.record_id: _new_row(p) for p in pick_list}
    pending_ids: set[str] = set()   # picks with an unverified address on file

    # ---- 1. reads (read-only in a dry run)
    setup_error = None
    people: dict = {}
    companies: dict = {}
    accounts: dict[str, Account] = {}
    holders: dict[str, set[str]] = {}
    try:
        if None in (attio, apify, vendor_env, transport, queue):
            built = _build_clients(fixtures_dir, cfg, apply)
            attio, apify, vendor_env, transport, queue = (
                given if given is not None else made
                for given, made in zip((attio, apify, vendor_env, transport, queue), built))
        # The catch-all control's second opinion, the domain's own MX
        # (free; `mxprobe.py`): only on a real run, never with fixtures or
        # an injected verifier, and only when `catch_all_mx_probe` is true (off pending Luka).
        if mx_probe is None and not fixtures_dir and isinstance(apify, ApifyClient) \
                and cfg.get('catch_all_mx_probe', False):
            mx_probe = mxprobe_mod.probe
        people = attio.by_ids(PEOPLE, [p.record_id for p in pick_list])
        account_ids = list(dict.fromkeys(
            a for a in (p.account_id or _company_id(people.get(p.record_id)) for p in pick_list) if a))
        companies = attio.by_ids(COMPANIES, account_ids) if account_ids else {}
        accounts = {rid: _account_from_company(rec) for rid, rec in companies.items()}
        accounts_mod.load_known_emails(attio, list(accounts.values()))
        if accounts:
            holders = _catch_all_holders(
                attio.referencing(PEOPLE, 'company', list(accounts), target_object=COMPANIES),
                attio.referencing(ENROLLMENTS, 'company', list(accounts),
                                  target_object=COMPANIES),
                {rid: companies[rid] for rid in accounts}, date.fromisoformat(today_s))
    except Exception as error:  # AttioError, or a client that cannot be built
        setup_error = f'{type(error).__name__}: {str(error)[:200]}'

    pick_stage = ledger.stage('pick')
    if setup_error:
        print(f'[contact] setup failed: {setup_error}', file=sys.stderr)
        pick_stage.arrive([p.record_id for p in pick_list])
        for p in pick_list:
            _stop(pick_stage, rows[p.record_id], 'contact:setup_failed', setup_error)
        passed: list[PickPerson] = []
    else:
        # ---- 2. pick
        passed = _pick_stage(pick_list, pick_stage, people=people, companies=companies,
                             accounts=accounts, holders=holders,
                             today=date.fromisoformat(today_s), rows=rows,
                             recheck_days=0 if retry_failed else RECHECK_DAYS,
                             pending_ids=pending_ids)

    # A re-check is re-verified on its own stage first; it reaches the
    # convention and the finders only when vulnv rejects its address. A
    # pending address (never verified) also falls through when vulnv has
    # nothing definite to say: only a valid one is used.
    lookups = [p for p in passed if not _is_recheck(p)]
    rechecks = [p for p in passed if _is_recheck(p)]
    rechecked_ok: list = []
    fallthrough: set[str] = set()

    # ---- 3. catch-all: known values first, the control only for the rest
    catch_all_map = {p.account.domain: p.account.catch_all for p in passed
                     if p.account.catch_all in ('Yes', 'No')}
    need_probe = list(dict.fromkeys(p.account.domain for p in passed
                                    if p.account.catch_all not in ('Yes', 'No')))
    control: dict = {}
    probed: dict[str, str] = {}
    with_email: list = []
    found_by_finders: list = []
    verified: list = []
    station_error = None
    vendor_calls: list[dict] = []

    # ---- 4. the reused stations, in run.py's order
    sink = _LazySink(os.path.join(directory, f'{started[:10]}-{_slug(label)}-contact-finds.jsonl'))
    try:
        if passed:
            probed = convention.probe_catch_all(need_probe, apify=apify, config=cfg,
                                                budget=budget, evidence=control,
                                                mx_probe=mx_probe)
            catch_all_map.update(probed)
        recheck_stage = ledger.stage('recheck')
        rechecked_ok = verify_mod.verify(rechecks, recheck_stage, apify=apify, config=cfg,
                                         budget=budget, catch_all=catch_all_map)
        recheck_stops = {s['id']: s['reason'] for s in recheck_stage.to_dict()['stopped']}
        rejected = {rid for rid, reason in recheck_stops.items() if reason == 'verify:invalid'}
        unsure = {rid for rid, reason in recheck_stops.items()
                  if rid in pending_ids and reason == 'verify:unknown'}
        for person in rechecked_ok:
            # a team-page address vulnv just confirmed teaches its domain's
            # convention to the colleagues looked up below, this run
            if person.record_id in pending_ids and person.email_verification == 'Verified' \
                    and not person.account.email_convention:
                person.account.known_emails.append(
                    (person.first_name, person.last_name, person.email or ''))
        for person in rechecks:
            if person.record_id not in rejected | unsure \
                    or not (person.first_name and person.last_name):
                continue
            row = rows[person.record_id]
            if person.record_id in rejected:
                row['recheck_invalid'] = person.email
            # a rejected address never teaches its domain's convention
            dead = (person.email or '').strip().lower()
            person.account.known_emails[:] = [k for k in person.account.known_emails
                                              if (k[2] or '').strip().lower() != dead]
            why = 'rejected' if person.record_id in rejected else 'not confirmed'
            recheck_stage.flag(person.record_id, 'contact:recheck_fell_through',
                               detail=f'{person.email} {why}; looked up instead')
            person.email = person.email_source = person.email_verification = None
            person.bench = False
            fallthrough.add(person.record_id)
            lookups.append(person)
        with_email, no_email = convention.apply_convention(
            lookups, ledger.stage('convention'), apify=apify, config=cfg, budget=budget,
            catch_all=catch_all_map)
        vendors = finders.build_vendors(cfg, vendor_env or {}, transport=transport or urllib_transport)
        found_by_finders, _ = finders.run_waterfall(
            no_email, ledger.stage('finders'), vendors=vendors, on_found=sink.append,
            budget=budget, config=cfg, calls=vendor_calls)
        verified = verify_mod.verify(with_email + found_by_finders,
                                     ledger.stage('verify'),
                                     apify=apify, config=cfg, budget=budget,
                                     catch_all=catch_all_map)
    except Exception as error:  # a vendor client raising mid-station: keep the evidence
        station_error = f'{type(error).__name__}: {str(error)[:200]}'
        traceback.print_exc(file=sys.stderr)
    finally:
        sink.close()

    # ---- 5. outcome
    found = _outcome_stage(passed, ledger.stage('outcome'), ledger=ledger,
                           verified=list(verified) + list(rechecked_ok),
                           station_error=station_error, attio=attio, holders=holders, rows=rows,
                           fallthrough=frozenset(fallthrough))

    # ---- 6. company facts
    attio_writes, learned = _company_facts(attio, passed, found, probed, apply=apply)

    # ---- 7. write
    written_ok = _write_stage(pick_list, ledger.stage('write'), attio=attio, people=people,
                              rows=rows, today=today_s, apply=apply)

    # ---- 8. queue
    _queue_stage(pick_list, ledger.stage('queue'), queue=queue, rows=rows, written_ok=written_ok)

    # ---- 9. report
    _attribute_costs(passed, ledger=ledger, with_email=with_email, found=found_by_finders,
                     rechecks=rechecks, probed=probed, unit=budget.unit_cost, rows=rows)
    for call in vendor_calls:
        if call['person_id'] in rows:
            rows[call['person_id']]['vendor_calls'].append(
                {k: call[k] for k in ('vendor', 'http_status', 'verdict', 'detail')})
    report_rows = []
    for p in pick_list:
        row = rows[p.record_id]
        row['outcome'] = _outcome_of(row)
        report_rows.append(row)
    counts = {o: sum(1 for r in report_rows if r['outcome'] == o) for o in OUTCOMES}
    total = round(budget.spent_usd, 4)
    # paid finds; a re-checked address on file is not a find
    n_found = sum(1 for r in report_rows if r['reason'] == 'found' and r['email_source'] != 'on_file')
    cost = {
        'total_usd': total,
        'by_kind': {k: round(v, 4) for k, v in budget.by_kind.items()},
        'found': n_found,
        'usd_per_found': round(total / n_found, 4) if n_found else None,
    }
    conventions = {p.account.domain: p.account.email_convention for p in passed
                   if p.account.email_convention}
    conventions.update(learned)
    extra = {
        **base,
        'rows': report_rows,
        'outcome_counts': counts,
        'replace': [r['record_id'] for r in report_rows if not r['outcome'].startswith('found_')],
        'rechecked': {'picks': len(rechecks),
                      'still_sendable': sum(1 for p in rechecks
                                            if rows[p.record_id]['reason'] == 'found'
                                            and rows[p.record_id]['email_source'] == 'on_file'),
                      'fell_through': len(fallthrough),
                      'replaced': sum(1 for rid in fallthrough
                                      if rows[rid]['reason'] == 'found')},
        # unverified addresses on file (team-page addresses): checked with
        # vulnv before any paid finder
        'pending_on_file': {'picks': len(pending_ids),
                            'used': sum(1 for rid in pending_ids
                                        if rows[rid]['reason'] == 'found'
                                        and rows[rid]['email_source'] == 'on_file'),
                            'fell_through': len(pending_ids & fallthrough)},
        'budget': budget.to_dict(),
        'catch_all': catch_all_map,
        'catch_all_control': control,
        'attio_writes': attio_writes,
        'conventions': conventions,
        'vendor_http_status': vendor_http_status(vendor_calls),
    }
    if setup_error:
        extra['setup_error'] = setup_error
    if station_error:
        extra['station_error'] = station_error
    for line in _vendor_warnings(vendor_calls):
        print(line, file=sys.stderr)
    return finish(extra, cost, error=bool(setup_error))


def vendor_http_status(calls: list[dict]) -> dict[str, dict[str, int]]:
    """{vendor: {'<http status> <verdict>': picks}}: what every finder
    vendor answered this run, counted per pick (Prospeo answers up to 50
    picks in one call; 'not_sent' is a pick an adapter skipped after three
    refusals in a row). A refusal or an error shows here with its status,
    so a vendor that stopped answering is visible in the report."""
    out: dict[str, dict[str, int]] = {}
    for call in calls:
        status = 'not_sent' if call['http_status'] is None else call['http_status']
        bucket = out.setdefault(call['vendor'], {})
        key = f"{status} {call['verdict']}"
        bucket[key] = bucket.get(key, 0) + 1
    return {vendor: dict(sorted(bucket.items())) for vendor, bucket in out.items()}


def _vendor_warnings(calls: list[dict]) -> list[str]:
    """One stderr line per vendor that refused or errored on any pick."""
    lines = []
    for vendor in dict.fromkeys(c['vendor'] for c in calls):
        bad = [c for c in calls if c['vendor'] == vendor and c['verdict'] in ('refused', 'error')]
        if not bad:
            continue
        refused = sum(1 for c in bad if c['verdict'] == 'refused')
        lines.append(f"[contact] WARNING: {vendor} did not answer {len(bad)} lookup(s) "
                     f"({refused} refused, {len(bad) - refused} error), first: "
                     f"{bad[0]['detail'][:120]}. Never read as a miss: those picks went on "
                     f"to the next vendor")
    return lines


def _slug(label: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', label.lower()).strip('-') or 'run'


# ------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python3 -m tools.finder.contact')
    parser.add_argument('--picks', required=True, help="the planner's contact.json")
    parser.add_argument('--label', default='batch')
    parser.add_argument('--apply', action='store_true',
                        help='write emails/check dates to Attio and queue found people')
    parser.add_argument('--cap-usd', type=float, default=None, dest='cap_usd',
                        help="override config.json's usd_per_run for this run")
    parser.add_argument('--fixtures', default=None,
                        help='offline run: DIR holds attio.json and vendors.json')
    parser.add_argument('--no-report', action='store_true', dest='no_report')
    parser.add_argument('--today', default=None, help='YYYY-MM-DD (tests)')
    parser.add_argument('--retry-failed', action='store_true', dest='retry_failed',
                        help='look up again people whose lookup failed inside RECHECK_DAYS '
                             '(after a vendor in the waterfall was broken or unfunded)')
    args = parser.parse_args(argv)
    if args.apply and args.fixtures:
        print('--apply and --fixtures cannot be combined: a fixture run never writes',
              file=sys.stderr)
        return 2
    exit_code, _report = run_contact(
        picks=args.picks, apply=args.apply, label=args.label, cap_usd=args.cap_usd,
        today=args.today, fixtures_dir=args.fixtures, no_report=args.no_report,
        retry_failed=args.retry_failed)
    return exit_code


if __name__ == '__main__':
    sys.exit(main())
