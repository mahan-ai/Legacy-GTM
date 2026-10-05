"""
The identity station of the find path (contract C8,
`context/process/16-account-identity-build.md`): the firm's own name and
company LinkedIn page, read off its homepage and checked against its domain.

Why it exists: on the 2026-10-05 proof run 13 of 50 Attio names were a
building or a parent brand from the Google Maps import ("Highland Ridge
Apartments" for irtliving.com), so the label model compared real staff with
the wrong firm and stopped 41 of them `label:different_company`; and 2 of 50
accounts carried another firm's LinkedIn page, so all four pulls came back
empty.

    site_identity(account, home)   the name the site writes, verified against the domain (free)
    repair_linkedin(...)           another company page when the pulls found nobody: the
                                   homepage link (free), else one Exa company search
    label_account_text(...)        the `account` text the label model reads

A name is verified when it shares a meaningful word with the domain label
(`irtliving` holds `irt`). Only a building or parent name in Attio is ever
replaced: `write` needs the Attio name to fail that check, the homepage not
to write the Attio name itself, AND a homepage name that reads as a firm's
to pass it, so a good name is never shortened ("Robbins Property Associates
LLC" stays) and a city's SEO title never replaces it ("Raleigh Property
Management | KRS Property Management" keeps "KRS Property Management").

Nothing here touches Attio. Corrections leave through the accounts CSV and
the ingest stamp writes them under --apply (C10).
"""
from __future__ import annotations

import html as html_mod
import json
import re
import unicodedata
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from urllib.parse import unquote

from .http import Page, Transport
from .models import Account, bare_domain

EXA_ENDPOINT = 'https://api.exa.ai/search'
EXA_COMPANY_RESULTS = 3
EXA_COMPANY_CHARS = 1500


@dataclass
class Identity:
    domain: str
    attio_name: str | None
    site_name: str | None        # the firm's own name, copied VERBATIM from its homepage
    name_source: str | None      # 'og_site_name' | 'json_ld' | 'title' | None
    name_action: str             # 'write' | 'keep' | 'unverified'
    attio_linkedin: str | None
    linkedin: str | None         # the company page the pulls use
    linkedin_source: str | None  # 'attio' | 'homepage' | 'exa' | None
    linkedin_action: str         # 'write' | 'keep' | 'none'
    detail: str = ''


# ------------------------------------------------------------- name rules

# Words that say what a firm does or is, not which firm it is. A name
# verifies against its domain only through a word outside this list, so
# "Property Management Inc" never verifies against
# chesapeakepropertymanagement.com, and "Vision Real Estate" never against
# realestate-elevated.com.
STOP_WORDS = frozenset({
    'the', 'and', 'for', 'our', 'your', 'with',
    'property', 'properties', 'management', 'mgmt', 'mgt', 'realty', 'real', 'estate',
    'apartments', 'apartment', 'apts', 'homes', 'home', 'housing', 'living', 'live',
    'rent', 'rental', 'rentals', 'residential', 'communities', 'community',
    'group', 'company', 'companies', 'services', 'inc', 'llc', 'ltd', 'corp',
})
# The same list without its function words: a word that says a name is a
# firm's ("Kelley Realty"), not a person's ("Emily Kelley") or a phrase's
# ("Apply Now").
FIRM_WORDS = STOP_WORDS - {'the', 'and', 'for', 'our', 'your', 'with'}

# Title segments that name a page, not a firm.
_GENERIC = frozenset({'home', 'homepage', 'home page', 'welcome', 'index', 'official site',
                      'official website'})
_WELCOME = re.compile(r'^welcome\s+to\s+', re.IGNORECASE)
# "Property Management in Beaufort SC", "Affordable Housing in Colorado",
# "Apartments for Rent": a service phrase, never a firm's name.
_SERVICE = re.compile(r'\b(in|near|serving|for)\b', re.IGNORECASE)
_SEPARATORS = re.compile(r'\s+-\s+|\s*[|–—•]\s*|\s*:(?!//)\s*')   # never a URL's "://"
_DOMAIN_TEXT = re.compile(r'[a-z0-9-]+(\.[a-z0-9-]+)+(/\S*)?')

_STATE_CODES = frozenset(
    'AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH '
    'NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split())
_STATE_NAMES = frozenset({
    'alabama', 'alaska', 'arizona', 'arkansas', 'california', 'colorado', 'connecticut',
    'delaware', 'florida', 'georgia', 'hawaii', 'idaho', 'illinois', 'indiana', 'iowa',
    'kansas', 'kentucky', 'louisiana', 'maine', 'maryland', 'massachusetts', 'michigan',
    'minnesota', 'mississippi', 'missouri', 'montana', 'nebraska', 'nevada', 'new hampshire',
    'new jersey', 'new mexico', 'new york', 'north carolina', 'north dakota', 'ohio',
    'oklahoma', 'oregon', 'pennsylvania', 'rhode island', 'south carolina', 'south dakota',
    'tennessee', 'texas', 'utah', 'vermont', 'virginia', 'washington', 'west virginia',
    'wisconsin', 'wyoming'})
_ORG_TYPES = frozenset({'organization', 'localbusiness', 'realestateagent', 'corporation'})


def _fold(value: str | None) -> str:
    decomposed = unicodedata.normalize('NFKD', value or '')
    return ''.join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _words(name: str | None) -> list[str]:
    return re.findall(r'[a-z0-9]+', _fold(name))


def name_tokens(name: str | None) -> list[str]:
    """The meaningful words of a name: 3+ characters, not a stop word."""
    return [t for t in _words(name) if len(t) >= 3 and t not in STOP_WORDS]


def domain_label(domain: str) -> str:
    """The domain without its TLD, letters and digits only:
    'alpha-pm.com' -> 'alphapm', 'beaufort.rent' -> 'beaufort'."""
    host = bare_domain(domain) or (domain or '').lower()
    labels = host.split('.')
    body = labels[:-1] if len(labels) > 1 else labels
    return re.sub(r'[^a-z0-9]', '', ''.join(body))


def _in_label(token: str, label: str, name: str | None) -> bool:
    """The token is a word of the label: it starts or ends the label, or
    sits next to a stop word or another word of the name. A token buried
    inside a longer word is not ('now' in 'snowdenproperties')."""
    known = STOP_WORDS | {w for w in _words(name) if len(w) >= 2}
    at = label.find(token)
    while at != -1:
        end = at + len(token)
        if (at == 0 or end == len(label) or any(label[:at].endswith(w) for w in known)
                or any(label.startswith(w, end) for w in known)):
            return True
        at = label.find(token, at + 1)
    return False


def name_verified(name: str | None, domain: str) -> bool:
    """True when a meaningful word of the name is a word of the domain
    label, run-together domains included (`irtliving` holds `irt`,
    `texasbmg` holds `bmg`, `1stchoiceinc` holds `choice`), but never a
    word buried inside another ('Apply Now' on snowdenproperties.com)."""
    label = domain_label(domain)
    return bool(label) and any(_in_label(t, label, name) for t in name_tokens(name))


def _reads_as_firm(name: str, domain: str) -> bool:
    """A name that may be written: it carries a firm word, or every
    meaningful word of it is in the domain. A person ('Emily Kelley' on
    kelleyrealty.com, 'John Smith, Broker') or a call to action ('New
    Listings' on newportproperties.com) verifies through one word but is
    neither."""
    label = domain_label(domain)
    return (any(w in FIRM_WORDS for w in _words(name))
            or all(_in_label(t, label, name) for t in name_tokens(name)))


def _same_firm(attio_name: str | None, site_name: str) -> bool:
    """The site writes the Attio name: a meaningful word in common, or the
    same words ('JK Residential Services Inc' on jkrsi.com, where 'jk' is
    too short to be a meaningful word)."""
    words = _words(attio_name)
    return bool(set(name_tokens(attio_name)) & set(name_tokens(site_name))) or (
        bool(words) and words == _words(site_name))


def _state_len(words: list[str]) -> int:
    """How many words at the end of `words` name a US state: 0, 1 or 2."""
    if len(words) >= 2 and ' '.join(words[-2:]).casefold() in _STATE_NAMES:
        return 2
    if words and (words[-1] in _STATE_CODES or words[-1].casefold() in _STATE_NAMES):
        return 1
    return 0


def _brand(words: list[str]) -> bool:
    """An all-caps word is a brand, not a city ('BMG Texas' on texasbmg.com)."""
    return any(len(w) > 1 and w.isupper() for w in words)


def _is_location(segment: str) -> bool:
    """A place, never a firm's name: one or two words and a state with
    nothing else ('Beaufort SC', 'Denver, Colorado'), or a state with
    industry words ('Texas Property Management Company'). A firm's own word
    beside industry words keeps a name ('Bay Management Group Texas', the
    og:site_name of texasbmg.com), and so does an all-caps word ('BMG
    Texas')."""
    words = re.findall(r'[A-Za-z]+', segment)
    core = [w for w in words if w.casefold() not in STOP_WORDS]
    state = _state_len(core)
    if not core or state == len(core):
        return bool(core)
    place = core[:len(core) - state]
    return (state > 0 and len(place) <= 2 and not _brand(place)
            and not any(w.casefold() in FIRM_WORDS for w in words))


def _is_seo_phrase(segment: str) -> bool:
    """Industry words first, then one or two words and maybe a state: a
    title written for a search ('Property Management Raleigh NC', live on
    raleighproperty.management 2026-10-05, where it verified through the
    city). Title segments only: a site's declared name can start that way
    ('Property Management Executives', the og:site_name of 619rental.com).
    'Raleigh Property Management' reads like 'Archway Communities' and stays
    a candidate; the site writing the Attio name is what keeps it from
    replacing a right one (`site_identity`)."""
    words = re.findall(r'[A-Za-z]+', segment)
    lead = 0
    while lead < len(words) and words[lead].casefold() in FIRM_WORDS:
        lead += 1
    rest = words[lead:]
    place = rest[:len(rest) - _state_len(rest)]
    return (lead > 0 and 1 <= len(place) <= 2 and not _brand(place)
            and not any(w.casefold() in STOP_WORDS for w in rest))


def _clean(value: str | None, domain: str, source: str) -> str | None:
    """The candidate as written, whitespace trimmed, or None when it is not
    a name: generic, a service phrase, a place, a title's search phrase, a
    URL, domain text, or outside 2-80 characters."""
    text = _WELCOME.sub('', ' '.join((value or '').split())).strip()
    if not 2 <= len(text) <= 80 or not re.search(r'[A-Za-z]', text):
        return None
    low = text.casefold()
    if low in _GENERIC or _SERVICE.search(text) or _is_location(text):
        return None
    if source == 'title' and _is_seo_phrase(text):
        return None
    if '://' in low or low.startswith('www.') or _DOMAIN_TEXT.fullmatch(low):
        return None
    if text == text.lower() and re.sub(r'[^a-z0-9]', '', text) == domain_label(domain):
        return None
    return text


class _HomeParser(HTMLParser):
    """og:site_name, the first <title> and the JSON-LD blocks of a page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.site_name: str | None = None
        self.title_parts: list[str] = []
        self.ld_blocks: list[str] = []
        self._in_title = False
        self._title_done = False
        self._ld: list[str] | None = None

    def handle_starttag(self, tag, attrs) -> None:
        a = {k.lower(): v or '' for k, v in attrs}
        if tag == 'meta' and self.site_name is None:
            key = (a.get('property') or a.get('name') or '').strip().lower()
            if key == 'og:site_name' and a.get('content', '').strip():
                self.site_name = a['content']
        elif tag == 'title' and not self._title_done:   # an inline SVG can carry its own
            self._in_title = True
        elif tag == 'script' and 'ld+json' in a.get('type', '').lower():
            self._ld = []

    def handle_endtag(self, tag) -> None:
        if tag == 'title' and self._in_title:
            self._in_title, self._title_done = False, True
        elif tag == 'script' and self._ld is not None:
            self.ld_blocks.append(''.join(self._ld))
            self._ld = None

    def handle_data(self, data) -> None:
        if self._in_title:
            self.title_parts.append(data)
        elif self._ld is not None:
            self._ld.append(data)


def _ld_names(blocks: list[str]) -> list[str]:
    """`name` of every Organization / LocalBusiness / RealEstateAgent /
    Corporation node, in page order (nested nodes and @graph included)."""
    out: list[str] = []

    def walk(node, depth: int) -> None:
        if depth > 8:
            return
        if isinstance(node, list):
            for item in node:
                walk(item, depth + 1)
            return
        if not isinstance(node, dict):
            return
        types = node.get('@type')
        types = types if isinstance(types, list) else [types]
        if any(isinstance(t, str) and t.casefold() in _ORG_TYPES for t in types):
            name = node.get('name')
            if isinstance(name, str) and name.strip():
                out.append(html_mod.unescape(name))
        for value in node.values():
            if isinstance(value, (dict, list)):
                walk(value, depth + 1)

    for block in blocks:
        try:
            walk(json.loads(block.strip()), 0)
        except ValueError:      # a broken block is skipped, never fatal
            continue
    return out


def site_candidates(html: str, domain: str) -> list[tuple[str, str]]:
    """(name, source) in rule order: og:site_name, JSON-LD names, then the
    <title> split on | – — • : and ' - '. Every value is split the same way
    and generic segments are dropped. Pure."""
    parser = _HomeParser()
    try:
        parser.feed(html or '')
        parser.close()
    except Exception:  # html.parser is lenient; a broken page just yields less
        pass
    raw = [(parser.site_name, 'og_site_name')]
    raw += [(name, 'json_ld') for name in _ld_names(parser.ld_blocks)]
    raw.append((''.join(parser.title_parts), 'title'))
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for value, source in raw:
        for segment in _SEPARATORS.split(value or ''):
            name = _clean(segment, domain, source)
            if name and name.casefold() not in seen:
                seen.add(name.casefold())
                out.append((name, source))
    return out


# --------------------------------------------------------- LinkedIn pages

_COMPANY_LINK = re.compile(r'linkedin\.com/company/([^/?#\s"\'<>\\&)]+)', re.IGNORECASE)


def company_links(text: str | None) -> list[str]:
    """Distinct `linkedin.com/company/<slug>` pages in the text, in order,
    as `https://www.linkedin.com/company/<slug>` (company URLs keep www.,
    the ingest gotcha). JSON-escaped slashes are read too."""
    out: list[str] = []
    seen: set[str] = set()
    for match in _COMPANY_LINK.finditer((text or '').replace('\\/', '/')):
        slug = unquote(match.group(1)).strip().rstrip('.,;')
        if slug and slug.casefold() not in seen:
            seen.add(slug.casefold())
            out.append(f'https://www.linkedin.com/company/{slug}')
    return out


def page_key(url: str | None) -> str | None:
    """A company page for comparison: case-insensitive, without scheme,
    www. and trailing slash (the slug when the URL has one)."""
    if not url or not url.strip():
        return None
    match = _COMPANY_LINK.search(url)
    if match:
        return unquote(match.group(1)).strip().casefold()
    value = re.sub(r'^[a-z][a-z0-9+.\-]*://', '', url.strip().casefold())
    return value.removeprefix('www.').rstrip('/')


def same_page(a: str | None, b: str | None) -> bool:
    return page_key(a) is not None and page_key(a) == page_key(b)


# ------------------------------------------------------------ the station

def _home_html(home: Page | None) -> str:
    return home.text if home is not None and home.status == 200 and home.text else ''


def _join(*parts: str) -> str:
    return '; '.join(p for p in parts if p)


def site_identity(account: Account, home: Page | None) -> Identity:
    """The name and company page the homepage gives, decided by the C8
    rules: `keep` when the Attio name is verified against the domain or the
    homepage writes it; else `write` the first verified homepage name that
    reads as a firm's; else `unverified`. Pure: `home` is the page
    `teampage.fetch_home` already fetched (None or a failed fetch reads as
    an empty page)."""
    domain = account.domain
    name = (account.name or '').strip()
    # Account.name falls back to the domain when Attio has no name: no name.
    attio_name = name if name and name.casefold() != domain else None
    html = _home_html(home)
    candidates = site_candidates(html, domain)
    verified = [c for c in candidates if name_verified(c[0], domain)]
    firms = [c for c in verified if _reads_as_firm(c[0], domain)]
    # The site writing the Attio name proves it as well as the domain does:
    # on raleighproperty.management "KRS Property Management" fails the
    # domain, but the site calls itself KRS, so the city's SEO title that
    # does pass ("Raleigh Property Management") never replaces it.
    on_site = next((c for c in candidates if _same_firm(attio_name, c[0])), None)
    label = domain_label(domain)
    if attio_name and name_verified(attio_name, domain):
        action, pick, detail = 'keep', (firms or candidates or [(None, None)])[0], ''
    elif on_site:
        action, pick = 'keep', on_site
        detail = f"attio name shares no word with {label!r}; the site's {on_site[1]} carries it"
    elif firms:
        action, pick = 'write', firms[0]
        detail = f"attio name shares no word with {label!r}; the site's {firms[0][1]} does"
    else:
        action, pick = 'unverified', (candidates or [(None, None)])[0]
        if not html:
            status = home.status if home is not None else 'not fetched'
            detail = f'homepage not read ({status}); attio name shares no word with {label!r}'
        elif verified:
            detail = (f'attio name shares no word with {label!r}; {verified[0][0]!r} does but '
                      'reads as a person or a phrase, not a firm')
        else:
            detail = f'neither the attio name nor a site name shares a word with {label!r}'

    links = company_links(html)
    attio_li = (account.linkedin or '').strip() or None
    if attio_li:
        linkedin, li_source, li_action = attio_li, 'attio', 'keep'
        if len(links) == 1 and not same_page(links[0], attio_li):
            detail = _join(detail, f'homepage links {links[0]}')
    elif len(links) == 1:
        linkedin, li_source, li_action = links[0], 'homepage', 'write'
    else:
        linkedin, li_source, li_action = None, None, 'none'
        if len(links) > 1:
            detail = _join(detail, f'homepage links {len(links)} company pages, none used')
    return Identity(domain=domain, attio_name=attio_name, site_name=pick[0], name_source=pick[1],
                    name_action=action, attio_linkedin=attio_li, linkedin=linkedin,
                    linkedin_source=li_source, linkedin_action=li_action, detail=detail)


def exa_company_linkedin(body: dict, domain: str) -> str | None:
    """The company page in the text of the first result on the account's
    own domain (a result on linkedin.com or another firm's site is never
    read). None when no such result names one."""
    for result in body.get('results') or []:
        if isinstance(result, dict) and bare_domain(str(result.get('url') or '')) == domain:
            links = company_links(result.get('text') if isinstance(result.get('text'), str) else '')
            if links:
                return links[0]
    return None


def _exa_usd(body: dict, config: dict) -> float:
    cost = body.get('costDollars')
    total = cost.get('total') if isinstance(cost, dict) else None
    if isinstance(total, (int, float)) and not isinstance(total, bool):
        return float(total)
    return float((config.get('unit_cost_usd') or {}).get('exa_company', 0.0))


def _found(identity: Identity, url: str, source: str) -> Identity:
    action = 'keep' if same_page(url, identity.attio_linkedin) else 'write'
    note = f"repair: {source} {identity.linkedin or 'none'} -> {url}"
    return replace(identity, linkedin=url, linkedin_source=source, linkedin_action=action,
                   detail=_join(identity.detail, note))


def repair_linkedin(account: Account, identity: Identity, home: Page | None, *,
                    transport: Transport, api_key: str | None,
                    config: dict) -> tuple[Identity, float]:
    """Look for the right company page once, after all four pulls answered
    empty (or there was no page): exactly one company link on the homepage
    (free), else one Exa company search by domain. A page equal to the one
    already tried is not a repair. Returns (identity, Exa usd); the caller
    gates the budget (api_key None = no Exa) and charges the usd. The key
    never reaches a detail."""
    tried = identity.linkedin
    links = company_links(_home_html(home))
    if len(links) == 1 and not same_page(links[0], tried):
        return _found(identity, links[0], 'homepage'), 0.0
    if not api_key:
        return replace(identity, detail=_join(identity.detail, 'repair: no Exa key or budget')), 0.0
    body = {'query': account.domain, 'category': 'company', 'numResults': EXA_COMPANY_RESULTS,
            'contents': {'text': {'maxCharacters': EXA_COMPANY_CHARS}}}
    response = transport(EXA_ENDPOINT, {'x-api-key': api_key}, body)
    if response.status != 200 or not isinstance(response.body, dict):
        return replace(identity, detail=_join(identity.detail,
                                              f'repair: exa answered {response.status}')), 0.0
    usd = _exa_usd(response.body, config)
    found = exa_company_linkedin(response.body, account.domain)
    if found is None:
        note = 'repair: exa has no company page on the domain'
    elif same_page(found, tried):
        note = f'repair: exa names the page already tried ({found})'
    else:
        return _found(identity, found, 'exa'), usd
    return replace(identity, detail=_join(identity.detail, note)), usd


def label_account_text(account: Account, identity: Identity | None) -> str:
    """What the label model reads as the account. A kept name is the Attio
    name; otherwise the site's own name rides along, so a building name in
    Attio no longer rejects real staff."""
    attio = (identity.attio_name if identity else None) or account.name
    if identity is None or identity.name_action == 'keep' or not identity.site_name:
        return f'{attio} ({account.domain})'
    return f'{attio}, which calls itself {identity.site_name} on its website ({account.domain})'
