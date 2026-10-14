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
import unicodedata
from dataclasses import dataclass, field

# -------------------------------------------------------------- normalisers

_SCHEME = re.compile(r'^[a-z][a-z0-9+.\-]*://', re.IGNORECASE)
_NAME_ALLOWED = re.compile(r"[^A-Za-z\-' ]")
_SLUG_STRIP = re.compile(r'[^a-z0-9]+')


def _host(value: str | None) -> str | None:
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
    return v


def bare_domain(value: str | None) -> str | None:
    """Strip scheme, strip a leading `www.`, lowercase, strip any trailing
    path/query/slash. `None` for blank input, for a `*.ueniweb.com`
    site-builder subdomain (bake-off 2026-09-10: two "domains" in the 50-
    account sample were exactly this and return nothing anywhere), and for
    anything with no dot (not a domain at all)."""
    v = _host(value)
    if v is None or site_builder_host(v):
        return None
    return v


def site_builder_host(value: str | None) -> str | None:
    """The host of a `*.ueniweb.com` site-builder subdomain (the one host
    `bare_domain` refuses although Attio stores it as the domain), else
    None. find names the Attio company by it so the account can still be
    marked searched (bug 22, 2026-10-09)."""
    v = _host(value)
    return v if v and v.endswith('.ueniweb.com') else None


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
    # companies.icp_status as read ('In ICP', 'Out - HOA', ...; None when
    # blank). The identity command's ICP pre-check asks only blank ones.
    icp_status: str | None = None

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
    email_source: str | None = None    # convention | findymail | prospeo | anymailfinder | icypeas | enrow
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
    usd: float            # what Apify billed (settled events x prices), 0.0 when unknown
    run_id: str | None = None
    error: str | None = None
    events: dict = field(default_factory=dict)   # chargedEventCounts, {} when unknown

    def billed_or(self, floor: float) -> float:
        """What Apify billed; only when it reported nothing, `floor` (the
        caller's estimate at the actor's prices). A run that was never
        created (no run id and not SUCCEEDED: the start POST failed or the
        client raised) billed nothing: $0, not the floor."""
        if self.usd:
            return self.usd
        return floor if self.run_id or self.status == 'SUCCEEDED' else 0.0


@dataclass
class Find:
    person_id: str        # Person.ledger_id
    vendor: str            # findymail | prospeo | anymailfinder | icypeas | enrow
    verdict: str           # 'found' | 'not_found' | 'refused' | 'error'
    email: str | None = None
    detail: str = ''
    credits: int = 0
    off_domain: bool = False   # email host != account.domain
    # The vendor's HTTP status for the call that gave this verdict (0 = no
    # answer at all); None when no call was made (an adapter stopped after
    # three refusals). Logged so a refusal or an error is never invisible.
    http_status: int | None = None


# ------------------------------------------------- the find path (WP-A, 2026-10-05)
#
# Shapes for `python3 -m tools.finder find`: two people sources (four persona
# LinkedIn pulls, the firm's own team pages) produce `SourceRecord`s, persona
# labelling and merge turn them into `FoundPerson`s (one C1 CSV row each).
# The run path above (Person/Find) is untouched and stays for history.

# Credentials and generational suffixes a name may trail, and honorifics it
# may lead with. Team pages write "Jane Doe, CPM" or "Dr. Jane Doe"; neither is
# part of the name a mailbox or a LinkedIn profile is keyed on.
NAME_SUFFIXES = ('jr', 'sr', 'ii', 'iii', 'iv', 'cpm', 'cam', 'ccim', 'arm', 'mba', 'cpa',
                 'esq', 'phd', 'crm', 'rpa', 'cfp', 'sphr', 'phr', 'pmp', 'jd', 'md', 'pe')
NAME_PREFIXES = ('mr', 'mrs', 'ms', 'miss', 'dr', 'prof')

# Split on whitespace and punctuation, but never inside a hyphenated or
# apostrophe'd name ("Anne-Marie", "O'Brien" stay one token each).
_KEY_SPLIT = re.compile(r"[^\w\-'\u2019]+")
_URN_PREFIXES = ('ACwAA', 'ACoAA')


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize('NFKD', value or '')
    return ''.join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _key_part(value: str | None) -> str:
    tokens = []
    for raw in _KEY_SPLIT.split(_fold(value or '')):
        letters = ''.join(c for c in raw if c.isalpha())
        if len(letters) > 1:          # a lone letter is an initial, not a name
            tokens.append(letters)
    return ''.join(tokens)


def name_key(first: str | None, last: str | None) -> str:
    """The one dedupe/match key for merge and replay: accents, case, initials
    and punctuation removed, so "José A. García-Ruiz" on LinkedIn and "Jose
    Garcia Ruiz" on a team page meet. Pure."""
    return f'{_key_part(first)} {_key_part(last)}'


def match_name_key(key: str, candidates) -> tuple[str | None, str | None]:
    """(candidate, tier) for the one candidate key that is the same person
    as `key`, else (None, None). Callers pass the keys of ONE account. On
    10-05 the same people were spelled "Steve" / "Steven", "Tom" /
    "Thomas", "Jenkins-Yates" / "James-Jenkins Yates", so after an exact key
    ('exact') it tries the key without spaces ('compact'), then the same
    last name with the same first initial ('initial'). A tier that finds
    more than one candidate matches nothing: two Smiths with a J are never
    guessed apart. Pure."""
    cands = list(dict.fromkeys(c for c in candidates if c and c.strip()))
    if not key or not key.strip():
        return None, None
    if key in cands:
        return key, 'exact'
    compact = [c for c in cands if c.replace(' ', '') == key.replace(' ', '')]
    if len(compact) == 1:
        return compact[0], 'compact'
    first, _, last = key.partition(' ')
    if first and last:
        same = [c for c in cands if c.partition(' ')[2] == last and c[:1] == first[:1]]
        if len(same) == 1:
            return same[0], 'initial'
    return None, None


def is_urn_url(url: str | None) -> bool:
    """True for an obfuscated `/in/ACwAA...` profile URL (Short mode), which
    never equals the public slug URL Attio holds for the same person."""
    ident = (url or '').rstrip('/').split('/in/', 1)[-1] if '/in/' in (url or '') else ''
    return ident.startswith(_URN_PREFIXES)


def _bare_token(token: str) -> str:
    return token.rstrip('.').casefold()


def split_full_name(full: str | None) -> tuple[str, str]:
    """A team page gives one string ("Dr. Jane van Dyke, CPM"); a person row
    needs first + last. First token is the first name, the rest is the last
    name, after honorifics, trailing credentials and middle initials go."""
    tokens = (full or '').split(',', 1)[0].split()
    while tokens and _bare_token(tokens[0]) in NAME_PREFIXES:
        tokens.pop(0)
    while tokens and _bare_token(tokens[-1]) in NAME_SUFFIXES:
        tokens.pop()
    if len(tokens) > 2:
        tokens = [tokens[0]] + [t for t in tokens[1:-1] if len(t.rstrip('.')) > 1] + [tokens[-1]]
    if not tokens:
        return '', ''
    if len(tokens) == 1:
        return split_name(tokens[0], '')[0], ''
    return split_name(tokens[0], ' '.join(tokens[1:]))


def linkedin_profile_url(raw: str | None,
                         public_identifier: str | None = None) -> tuple[str | None, str | None]:
    """(profile url, urn). Short-mode pulls mostly return obfuscated URN URLs
    (`/in/ACwAA...`, 360 of 571 on 2026-10-05); those are kept as the URL
    and also returned as the URN, so a later slug resolve still has a handle.
    A public identifier, when present, always wins."""
    if public_identifier and public_identifier.strip():
        return f'https://www.linkedin.com/in/{public_identifier.strip()}', None
    value = (raw or '').strip().split('?', 1)[0].split('#', 1)[0].rstrip('/')
    if '/in/' not in value:
        return None, None
    ident = value.split('/in/', 1)[1].split('/', 1)[0].strip()
    if not ident:
        return None, None
    url = f'https://www.linkedin.com/in/{ident}'
    if ident.startswith(_URN_PREFIXES):
        return url, ident
    return url, None


@dataclass
class SourceRecord:
    """One person as one source saw them, before persona labelling and
    merge. Every record keeps its source identity (`ledger_id`) so the label
    and merge stages can account for it."""
    account: Account
    source: str                      # 'linkedin' | 'website'
    first_name: str
    last_name: str
    job_title: str | None
    linkedin: str | None = None
    urn: str | None = None
    profile_company: str | None = None
    # LinkedIn only: True when the chosen current position is the account's
    # company, False when it is another company, None unknown (and website).
    company_match: bool | None = None
    # False when a LinkedIn item has no current position at all.
    current: bool = True
    pulls: list[str] = field(default_factory=list)
    page_url: str | None = None
    # website only: the person's own address printed next to them on the
    # firm's page (`teampage.site_email`), unverified
    email: str | None = None
    seq: int = 0
    persona: str | None = None
    persona_reason: str | None = None
    persona_source: str | None = None   # 'rule' | 'model'

    @property
    def full_name(self) -> str:
        return f'{self.first_name} {self.last_name}'.strip()

    @property
    def key(self) -> str:
        return name_key(self.first_name, self.last_name)

    @property
    def ledger_id(self) -> str:
        domain = self.account.domain
        if self.source == 'linkedin':
            if self.linkedin:
                tail = self.urn or self.linkedin.rstrip('/').split('/in/', 1)[-1]
                return f'li:{domain}:{tail}'
            if not self.key.strip():
                return f'li:{domain}:noname-{self.seq}'
            return f'li:{domain}:name-{_slug(self.key)}-{self.seq}'
        return f'web:{domain}:{_slug(self.key)}'


@dataclass
class FoundPerson:
    """One C1 CSV row: a labelled person after merge across sources."""
    account: Account
    first_name: str
    last_name: str
    job_title: str
    linkedin: str | None
    persona: str
    target_level: str
    role_type: str
    found_via: str                   # 'linkedin' | 'website' | 'linkedin, website'
    record_ids: list[str]            # SourceRecord.ledger_id values, primary first
    # printed on the firm's team page next to the person; never in the C1
    # CSV (no email columns), handed to ingest in the site-email facts file
    email: str | None = None
    email_page: str | None = None

    @property
    def full_name(self) -> str:
        return f'{self.first_name} {self.last_name}'.strip()

    @property
    def ledger_id(self) -> str:
        return self.record_ids[0]
