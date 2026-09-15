"""
Every shared dataclass for tools/finder lives here, and nothing else does —
U2/U3/U4 (roster, rank, convention, finders, verify) all import from this
module rather than defining their own shapes, so a `Person` built by one
station is the exact same object the next station reads.

CANONICAL SPINE FILE (unit U1, WP3): this is the contract every other unit
in WP3 codes against. If another module in this tool defines its own
`Person`/`Find`/`Account` shape, that module is out of sync with the spine
and needs to be updated to import from here instead — see this unit's
hand-off notes for the conflict found on 2026-09-14.

Also home to the two normalisation helpers every station needs and none
should reimplement: `bare_domain` (Attio `domains` values -> the plain host
every vendor call and every ledger id is keyed on) and `split_name` (roster
names -> the two clean strings every finder rung sends).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# -------------------------------------------------------------- normalisers

_SCHEME = re.compile(r'^[a-z][a-z0-9+.\-]*://', re.IGNORECASE)
_NAME_ALLOWED = re.compile(r"[^A-Za-z\-' ]")
_SLUG_STRIP = re.compile(r'[^a-z0-9]+')


def bare_domain(value: str | None) -> str | None:
    """Strip scheme, strip a leading `www.`, lowercase, strip any trailing
    path/query/slash. `None` for blank input, for a `*.ueniweb.com`
    site-builder subdomain (bake-off 2026-09-10: two "domains" in the 50-
    account sample were exactly this and return nothing anywhere), and for
    anything with no dot (not a domain at all)."""
    if not value:
        return None
    v = value.strip().lower()
    if not v:
        return None
    v = _SCHEME.sub('', v)
    if v.startswith('www.'):
        v = v[4:]
    v = v.split('/', 1)[0].split('?', 1)[0].split('#', 1)[0]
    v = v.rstrip('.')
    if not v or '.' not in v:
        return None
    if v.endswith('.ueniweb.com'):
        return None
    return v


def split_name(first: str | None, last: str | None) -> tuple[str, str]:
    """Roster names, cleaned once so every downstream station and every
    finder vendor gets the same strings. Strips trailing credentials after
    a comma from `last` (`'Doe, CPM'` -> `'Doe'`; the bake-off's roster
    carried exactly this shape and no vendor documents handling it) and
    strips anything that isn't a letter, hyphen, apostrophe or space from
    both. Case is preserved as given — this is cleanup, not re-titling."""
    def clean(s: str | None) -> str:
        return _NAME_ALLOWED.sub('', s or '').strip()

    last_no_creds = (last or '').split(',', 1)[0]
    return clean(first), clean(last_no_creds)


def _slug(value: str) -> str:
    v = _SLUG_STRIP.sub('-', (value or '').lower()).strip('-')
    return v or 'x'


# ------------------------------------------------------------------ records

@dataclass
class Account:
    record_id: str            # Attio companies record_id
    name: str
    domain: str                # bare, lowercased, no scheme, no www
    linkedin: str | None       # company page URL, KEEPS the leading www. (ingest gotcha)
    employee_range: str | None
    sub_niche: list[str]
    sweep_state: str | None
    catch_all: str | None          # 'Yes' | 'No' | 'Unknown' | None, from Attio
    email_convention: str | None   # from Attio
    # (first, last, email) of VERIFIED people at this account, from Attio.
    known_emails: list[tuple[str, str, str]] = field(default_factory=list)

    @property
    def ledger_id(self) -> str:
        return f'acct:{self.domain}'


@dataclass
class Person:
    account: Account
    first_name: str
    last_name: str
    job_title: str | None = None
    urn: str | None = None             # 'ACwAA…' parsed out of the roster linkedinUrl
    linkedin: str | None = None        # public https://www.linkedin.com/in/<slug>, after resolve
    location: str | None = None
    roster_company: str | None = None  # currentPositions[0].companyName
    target_level: str | None = None    # L1..L4
    role_type: str | None = None       # Attio role_type option title
    function: str | None = None        # Ops | Leasing | Maintenance
    # How the title above was classified: 'regex' (tools/ingest/enrich.py's
    # lookup tables answered it) or 'model' (the tail in tools/ingest/llm.py
    # answered what the tables could not). Never written to Attio — rank.py
    # orders candidates by it, regex-classified first, so a model guess
    # never outranks a deterministic classification inside a slice.
    title_source: str | None = None
    approach: str | None = None        # sales | podcast | mentorship | content
    slice: str | None = None           # f'{function}/{target_level}/{approach}'
    email: str | None = None
    email_source: str | None = None    # convention | findymail | prospeo | anymailfinder
    email_verification: str | None = None  # Verified | Invalid | Catch-all | Unknown
    bench: bool = False

    @property
    def ledger_id(self) -> str:
        # The roster URN is stable across a run and unique per person; when a
        # row has none yet (still ranked, not yet rostered again, or a
        # fixture row with no LinkedIn presence) the slugified name is the
        # fallback — stable enough within one account for the ledger law
        # (no row vanishes, no row passes twice), not a global identity.
        if self.urn:
            return f'person:{self.account.domain}:{self.urn}'
        return f'person:{self.account.domain}:{_slug(self.first_name)}-{_slug(self.last_name)}'


@dataclass
class ApifyRun:
    actor: str
    status: str          # SUCCEEDED | FAILED | TIMED-OUT | ABORTED | ERROR
    items: list[dict]
    usd: float            # run.usageTotalUsd, 0.0 when unknown
    run_id: str | None = None
    error: str | None = None


@dataclass
class Find:
    person_id: str        # Person.ledger_id
    vendor: str            # findymail | prospeo | anymailfinder
    verdict: str           # 'found' | 'not_found' | 'refused' | 'error'
    email: str | None = None
    detail: str = ''
    credits: int = 0
    off_domain: bool = False   # email host != account.domain
