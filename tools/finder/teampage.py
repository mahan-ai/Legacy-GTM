"""
The website people source of the find path: read the firm's own team pages.
On 2026-10-05 team pages found 31 of the 45 executives the old finder
missed, 8 of them nowhere else (`context/outbound-2026-10.html`).

Three steps per account, ledger unit `site:<domain>` (stage website):

1. Take the homepage the identity station already fetched (`fetch_home`,
   one fetch per account per run) and fetch the usual paths
   (`team_pages.paths`) on the host the homepage ends up on (a firm that
   moved domains redirects; the old host's /team usually 404s), plus up to
   3 team links the homepage itself carries (`home_links`). Free. Keep
   pages whose text holds people words (`team_pages.keywords`).
2. Only when no page qualifies: one Exa search restricted to the firm's
   domain (about $0.01, budgeted), for the firm's own site name when the
   identity station is fixing a building name in Attio.
3. One cheap-model call per account copies name + title off the page text.

The model may only copy. Every returned row is checked against the page
text (`validate_rows`, ledger unit `xr:<domain>:<i>`, stage extract): a
name or title that is not literally on the page is stopped, so an invented
person or a "completed" title never reaches the bank.

Fetching runs in a thread pool; every ledger write, budget gate and charge
happens in the main thread in input order.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from html.parser import HTMLParser
from urllib.parse import unquote, urldefrag, urljoin, urlparse

from .budget import Budget
from .http import Page, PageFetcher, Transport
from .model import ModelError, parse_json_object
from .models import Account, SourceRecord, bare_domain, name_key, split_full_name

EXA_ENDPOINT = 'https://api.exa.ai/search'

EMAIL_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._%+\-]*@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}')

# Shared inboxes, never a person's address (the report: 96 of 111 own-domain
# addresses on small local-business sites were role addresses). Compared on
# the local part's letters only ("leasing.office2" -> "leasingoffice").
ROLE_LOCALS = frozenset({
    'info', 'sales', 'admin', 'support', 'contact', 'contactus', 'hello', 'help', 'office',
    'team', 'marketing', 'billing', 'accounts', 'accounting', 'hr', 'jobs', 'careers',
    'noreply', 'donotreply', 'webmaster', 'postmaster', 'enquiries', 'inquiries', 'inquiry',
    'service', 'services', 'customerservice', 'mail', 'general', 'leasing', 'rent', 'rentals',
    'rental', 'lease', 'leases', 'management', 'manager', 'propertymanagement', 'pm',
    'property', 'properties', 'maintenance', 'repairs', 'workorders', 'frontdesk', 'reception',
    'applications', 'apply', 'residents', 'resident', 'tenants', 'owners', 'owner', 'operations',
    'ops', 'ar', 'ap', 'payments', 'payables', 'receivables', 'compliance', 'legal', 'media',
    'press', 'news', 'events', 'feedback', 'privacy', 'security', 'it', 'tech', 'web',
    'website', 'online', 'mailbox', 'email', 'hiring', 'recruiting', 'staff', 'all',
})
# Role words that start a longer shared local ("leasingoffice", "rentals2").
ROLE_PREFIXES = ('leasing', 'rental', 'maintenance', 'accounting', 'billing', 'career',
                 'application', 'frontdesk', 'reception', 'noreply', 'donotreply', 'info',
                 'office', 'propertymanag', 'customerserv', 'workorder', 'resident')

EXTRACT_SYSTEM = """You read the text of a company's own web pages and list the people who work there.

Reply with ONLY one JSON object, no prose and no code fences:
{"people": [{"name": "Jane Doe", "title": "Director of Leasing", "page": "<the PAGE url the person is on>"}]}

Rules:
- Copy each name and each title exactly as written in the text. Never add a person.
- Never complete, guess, expand, shorten or translate a title. If the text gives no title for a person, leave that person out.
- Only people the text presents as working at the company: team, leadership, staff, owners.
- Leave out testimonial writers, clients, residents, quote authors and people from other companies.
- If nobody qualifies, reply {"people": []}."""

_SKIP_TAGS = frozenset({'script', 'style', 'noscript', 'svg', 'template'})
_BLOCK_TAGS = frozenset({'p', 'div', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'br', 'tr',
                         'td', 'th', 'section', 'article', 'header', 'footer', 'ul', 'ol',
                         'table', 'nav', 'main', 'aside', 'dl', 'dt', 'dd', 'figure',
                         'figcaption', 'blockquote', 'address'})


def decode_cfemail(hex_text: str) -> str | None:
    """Cloudflare's email obfuscation (`data-cfemail="<hex>"`, or a link to
    `/cdn-cgi/l/email-protection#<hex>`): the first byte is the key, every
    following byte XOR the key is one character. What a visitor's browser
    shows; None when the hex is not that."""
    try:
        raw = bytes.fromhex((hex_text or '').strip())
    except ValueError:
        return None
    if len(raw) < 4:
        return None
    text = ''.join(chr(b ^ raw[0]) for b in raw[1:])
    return text if EMAIL_RE.fullmatch(text) else None


def _link_email(href: str) -> str | None:
    href = (href or '').strip()
    if href.lower().startswith('mailto:'):
        address = unquote(href[7:].split('?', 1)[0]).strip()
        return address if EMAIL_RE.fullmatch(address) else None
    if '/cdn-cgi/l/email-protection#' in href:
        return decode_cfemail(href.rsplit('#', 1)[1])
    return None


class _TextParser(HTMLParser):
    """Visible text. An address a visitor sees but the markup hides (a
    mailto: link behind "Email Jane", Cloudflare's obfuscated span) is
    written into the text where the link sits, so the team-page email
    check reads what the page shows."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0
        self.links: list[tuple[str | None, int]] = []   # open <a>: (address, parts index)
        self.hidden: list[str] = []                       # open tags whose text is replaced

    def handle_starttag(self, tag, attrs) -> None:
        if tag in _SKIP_TAGS:
            self.skip += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append('\n')
        values = dict(attrs)
        if values.get('data-cfemail') is not None:
            address = decode_cfemail(values.get('data-cfemail') or '')
            if address and not self.skip:
                self.parts.append(f' {address} ')
            self.hidden.append(tag)
        elif self.hidden and tag == self.hidden[-1]:
            self.hidden.append(tag)
        if tag == 'a':
            self.links.append((_link_email(values.get('href') or ''), len(self.parts)))

    def handle_startendtag(self, tag, attrs) -> None:
        if tag in _BLOCK_TAGS:
            self.parts.append('\n')

    def handle_endtag(self, tag) -> None:
        if tag in _SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append('\n')
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()
        if tag == 'a' and self.links:
            address, start = self.links.pop()
            if address and not self.skip and \
                    address.lower() not in ''.join(self.parts[start:]).lower():
                self.parts.append(f' {address} ')

    def handle_data(self, data) -> None:
        if not self.skip and not self.hidden:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    """Visible text, one block per line. Script/style text is dropped so a
    name inside page code can never pass the literal-copy check."""
    parser = _TextParser()
    try:
        parser.feed(html or '')
        parser.close()
    except Exception:  # html.parser is lenient; a broken page just yields less text
        pass
    lines = (' '.join(line.split()) for line in ''.join(parser.parts).split('\n'))
    return '\n'.join(line for line in lines if line)


def page_has_people(text: str, keywords: list[str]) -> bool:
    folded = (text or '').casefold()
    return any(re.search(r'\b' + re.escape(k.casefold()) + r'\b', folded) for k in keywords)


def _is_error(status: int) -> bool:
    """No answer, blocked, or a server error. A 404 is the site's answer
    (the path does not exist) and is not counted."""
    return status == 0 or status in (401, 403, 429) or status >= 500


def fetch_home(account: Account, *, fetch: PageFetcher) -> tuple[Page, int]:
    """The firm's homepage, fetched once per account per run: the identity
    station reads the firm's name and LinkedIn link off it, and the website
    reader reuses it as its first page. https first, http when https gets no
    answer. Returns (page, fetch errors)."""
    errors = 0
    home = fetch(f'https://{account.domain}/')
    if home.status == 0:
        errors += 1
        home = fetch(f'http://{account.domain}/')
    if _is_error(home.status):
        errors += 1
    return home, errors


# Reach leak 2026-10-09: 15 of 90 readable sites linked their team page from
# the homepage at a path outside `team_pages.paths` (/about-us/meet-team,
# /management-team, /agents, /About-us/Management). Words in path order of
# trust: a link naming only "management" is often a services page, so it
# gets a slot only when fewer than HOME_LINKS links name a stronger word.
LINK_WORDS = ('team', 'staff', 'leadership', 'agents', 'people', 'meet', 'professionals',
              'management')
HOME_LINKS = 3
_HREF = re.compile(r'''<a\b[^>]*?\bhref\s*=\s*["']?([^"'\s>]+)''', re.IGNORECASE)
_FILE = re.compile(r'\.(pdf|jpe?g|png|gif|webp|svg|mp4|docx?)$', re.IGNORECASE)


def home_links(home: Page, final_host: str, paths: list[str]) -> list[str]:
    """Up to HOME_LINKS links on the homepage to a page on its own host
    whose path names people (LINK_WORDS), never one of the usual `paths`."""
    if home.status != 200 or not home.text:
        return []
    skip = {p.rstrip('/').lower() for p in paths} | {''}
    ranked: list[tuple[int, str]] = []
    for href in _HREF.findall(home.text):
        url = urldefrag(urljoin(home.url, unescape(href)))[0]
        parts = urlparse(url)
        path = parts.path.rstrip('/').lower()
        if parts.scheme not in ('http', 'https') or path in skip or _FILE.search(path) \
                or bare_domain(parts.hostname or '') != final_host \
                or any(seen == url for _, seen in ranked):
            continue
        rank = next((i for i, word in enumerate(LINK_WORDS) if word in path), None)
        if rank is not None:
            ranked.append((rank, url))
    return [url for _, url in sorted(ranked, key=lambda pair: pair[0])[:HOME_LINKS]]


def gather_pages(account: Account, *, fetch: PageFetcher, config: dict,
                 home: tuple[Page, int] | None = None) -> tuple[list[Page], dict]:
    """Free fetches only. `home` is `fetch_home`'s answer when the identity
    station already has it (never fetched twice). Fetches the usual paths
    plus the homepage's own team links (`home_links`). Returns the people
    pages (text already converted) and {final_host, redirected, errors,
    unreadable}; unreadable = not one fetch got an answer (bug 14)."""
    tp = config['team_pages']
    home, errors = home if home is not None else fetch_home(account, fetch=fetch)
    final_host = bare_domain(urlparse(home.url).hostname or '') or account.domain
    scheme = 'http' if home.status and home.url.startswith('http://') else 'https'
    candidates = [home] + [fetch(f'{scheme}://{final_host}{path}') for path in tp['paths']] \
        + [fetch(url) for url in home_links(home, final_host, tp['paths'])]
    errors += sum(1 for page in candidates[1:] if _is_error(page.status))
    unreadable = all(_is_error(page.status) for page in candidates)

    pages: list[Page] = []
    seen_urls: set[str] = set()
    seen_text: set[str] = set()
    for page in candidates:
        if page.status != 200 or not page.text:
            continue
        text = html_to_text(page.text)
        digest = hashlib.sha1(text.encode('utf-8')).hexdigest()
        if page.url in seen_urls or digest in seen_text or not page_has_people(text, tp['keywords']):
            continue
        seen_urls.add(page.url)
        seen_text.add(digest)
        pages.append(Page(status=200, url=page.url, text=text, content_type=page.content_type))
    info = {'final_host': final_host, 'redirected': final_host != account.domain, 'errors': errors,
            'unreadable': unreadable}
    return pages, info


class ExaFailed(RuntimeError):
    """The Exa search could not answer. The message never carries the key."""


def exa_search(account: Account, *, transport: Transport, config: dict, api_key: str,
               final_host: str | None = None,
               name: str | None = None) -> tuple[list[Page], float | None]:
    """One site-restricted search for the firm's leadership page, used only
    when no usual path had people words. `name` is the firm's own site name
    when the identity station is fixing the Attio name (a building name finds
    a building's page). Returns the people pages and Exa's own cost when it
    reports one."""
    tp = config['team_pages']
    domains = [account.domain]
    if final_host and final_host != account.domain:
        domains.append(final_host)
    body = {
        'query': f'{name or account.name} leadership team',
        'numResults': tp['exa_num_results'],
        'includeDomains': domains,
        'contents': {'text': {'maxCharacters': tp['exa_max_chars']}},
    }
    response = transport(EXA_ENDPOINT, {'x-api-key': api_key}, body)
    text = (response.text or '').replace(api_key, '***') if api_key else (response.text or '')
    if response.status != 200 or not isinstance(response.body, dict):
        lowered = text.lower()
        if response.status == 402 or 'NO_MORE_CREDITS' in text or 'credits limit' in lowered:
            raise ExaFailed(f'credits: {response.status} {text[:160]}')
        raise ExaFailed(f'{response.status}: {text[:200]}')
    results = response.body.get('results')
    if not isinstance(results, list):
        raise ExaFailed('200: no results list')
    pages = []
    for result in results:
        if not isinstance(result, dict):
            continue
        page_text = result.get('text') or ''
        if isinstance(page_text, str) and page_has_people(page_text, tp['keywords']):
            pages.append(Page(status=200, url=str(result.get('url') or ''), text=page_text))
    cost = (response.body.get('costDollars') or {})
    total = cost.get('total') if isinstance(cost, dict) else None
    usd = float(total) if isinstance(total, (int, float)) and not isinstance(total, bool) else None
    return pages, usd


def build_extract_message(account: Account, pages: list[Page], max_chars: int) -> tuple[str, bool]:
    """The user message for one account. Cut at `max_chars` so one huge
    page cannot blow the model's context or the budget."""
    message = f'TASK: extract_people\nACCOUNT: {account.name} ({account.domain})\n'
    truncated = False
    for page in pages:
        chunk = f'=== PAGE {page.url} ===\n{page.text}\n'
        room = max_chars - len(message)
        if len(chunk) > room:
            if room > 0:
                message += chunk[:room]
            truncated = True
            break
        message += chunk
    return message, truncated


_QUOTES = str.maketrans({'‘': "'", '’': "'", '“': "'", '”': "'", '"': "'",
                         '–': '-', '—': '-'})


def _flat(value: str) -> str:
    decomposed = unicodedata.normalize('NFKD', value or '')
    plain = ''.join(c for c in decomposed if not unicodedata.combining(c)).casefold()
    return ' '.join(plain.translate(_QUOTES).split())


# How far (characters of flattened page text) a title may sit from its
# name. A team card reads "Name / Title" or "Title / Name" within a line or
# two; a bio paragraph can sit between a name and nothing else.
NEAR_CHARS = 150


def _spans(needle: str, hay: str) -> list[tuple[int, int]]:
    out, start = [], hay.find(needle)
    while needle and start >= 0:
        out.append((start, start + len(needle)))
        start = hay.find(needle, start + 1)
    return out


def _gap(a: tuple[int, int], b: tuple[int, int]) -> int:
    return max(0, max(a[0], b[0]) - min(a[1], b[1]))


def _near(name: str, title: str, others: set[str], page: str) -> bool:
    """True when some copy of the title sits within NEAR_CHARS of some copy
    of the name with no other extracted name in between. A team grid
    shifted by one (A's name paired with B's title) puts B's name between
    them. Not caught: a page that prints each title BEFORE its name, shifted
    the other way; the gap there looks the same as a correct pair."""
    for n in _spans(name, page):
        for t in _spans(title, page):
            if _gap(n, t) > NEAR_CHARS:
                continue
            between = page[min(n[1], t[1]):max(n[0], t[0])]
            if not any(other in between for other in others):
                return True
    return False


def validate_rows(rows: list, page_text: str) -> list[tuple[dict, str | None]]:
    """Each model row with its stop code, or None when it may pass. Pure.
    The literal-copy check is what lets a cheap model touch people data:
    it can leave someone out, but it cannot add anyone, embellish a title,
    or hand one person's title to another (the title must sit next to the
    name with no other extracted name between them)."""
    page = _flat(page_text)
    names = {_flat(r['name']) for r in rows
             if isinstance(r, dict) and isinstance(r.get('name'), str) and _flat(r['name'])}
    seen: set[str] = set()
    out: list[tuple[dict, str | None]] = []
    for row in rows:
        if not isinstance(row, dict):
            out.append((row, 'extract:name_not_on_page'))
            continue
        name = row.get('name') if isinstance(row.get('name'), str) else ''
        title = row.get('title') if isinstance(row.get('title'), str) else ''
        if not title.strip():
            out.append((row, 'extract:no_title'))
            continue
        if _flat(name) not in page:
            out.append((row, 'extract:name_not_on_page'))
            continue
        if _flat(title) not in page:
            out.append((row, 'extract:title_not_on_page'))
            continue
        flat_name = _flat(name)
        # a name inside another ("Ann Able" / "Ann Able Jr") is not a rival
        others = {n for n in names if flat_name not in n and n not in flat_name}
        if not _near(flat_name, _flat(title), others, page):
            out.append((row, 'extract:title_not_near_name'))
            continue
        first, last = split_full_name(name)
        if not first or not last:
            out.append((row, 'extract:incomplete_name'))
            continue
        key = name_key(first, last)
        if key in seen:
            out.append((row, 'extract:duplicate'))
            continue
        seen.add(key)
        out.append((row, None))
    return out


def is_role_local(local: str) -> bool:
    core = re.sub(r'[^a-z]', '', (local or '').lower())
    return not core or core in ROLE_LOCALS or core.startswith(ROLE_PREFIXES)


def _letters(value: str) -> str:
    folded = unicodedata.normalize('NFKD', value or '').encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[^a-z]', '', folded.lower())


def fits_name(local: str, first: str, last: str) -> bool:
    """The address reads as this person's: its letters spell a common
    pattern of the name (firstlast, flast, firstl, lastfirst, lastf, with
    any separators: jane.doe, j.doe, jdoe, doe.j), or start or end with the
    whole first name (3+ letters: jane, janed, doe.jane; never "joanne"
    for Ann). The bare last name alone does
    not count (a sister or a son shares it at a family firm), so a
    colleague's address printed next to the name fails here. Kept apart
    from `convention.py`: the find path never imports the email stations."""
    core, f, l = _letters(local), _letters(first), _letters(last)
    if not core or not f or not l:
        return False
    spelled = {f + l, f[0] + l, f + l[0], l + f, l + f[0]}
    return core in spelled or (len(f) >= 3 and (core.startswith(f) or core.endswith(f)))


def site_email(name: str, first: str, last: str, others: set[str], page_text: str,
               hosts: set[str]) -> str | None:
    """The person's own email when the page prints one next to them, else
    None. Pure. Every rule fails closed:

    - copied from the page text verbatim (the regex reads the text, it never
      builds an address), lowercased;
    - at the firm's own domain (the account's domain or the host its
      homepage redirects to, or a subdomain of either);
    - not a shared inbox (`is_role_local`);
    - within NEAR_CHARS of the person's name with no other extracted name in
      between (the same rule as the title);
    - reads as this person's (`fits_name`);
    - exactly one such address: two different ones next to a name is a
      shared card, so neither is kept."""
    flat_page = _flat(page_text)
    flat_name = _flat(name)
    found: set[str] = set()
    for match in EMAIL_RE.finditer(page_text or ''):
        address = match.group(0).strip('.').lower()
        local, _, host = address.partition('@')
        if not any(host == h or host.endswith('.' + h) for h in hosts if h):
            continue
        if is_role_local(local) or not fits_name(local, first, last):
            continue
        if not _near(flat_name, _flat(address), others, flat_page):
            continue
        found.add(address)
    return found.pop() if len(found) == 1 else None


def site_row_id(account: Account) -> str:
    return f'site:{account.domain}'


def read_team_pages(accounts: list[Account], website_stage, extract_stage, *,
                    fetch: PageFetcher, exa_transport: Transport, model, config: dict,
                    budget: Budget, exa_key: str | None, use_model: bool = True,
                    homes: dict[str, tuple[Page, int]] | None = None,
                    exa_names: dict[str, str] | None = None,
                    ) -> tuple[list[SourceRecord], dict[str, str]]:
    """Run the website source for every account. `homes` are the homepages
    the identity station fetched ({domain: fetch_home answer}); `exa_names`
    the site names to search Exa for ({domain: name}, only where the Attio
    name is being fixed). Returns the extracted people as SourceRecords and
    {domain: 'passed' | stop code}."""
    tp = config['team_pages']
    homes = homes or {}
    exa_names = exa_names or {}
    website_stage.arrive([site_row_id(a) for a in accounts])
    status: dict[str, str] = {}

    def stop(account: Account, reason: str, detail: str = '') -> None:
        website_stage.stop(site_row_id(account), reason, detail=detail)
        status[account.domain] = reason

    if not use_model or model is None or not model.available():
        for account in accounts:
            stop(account, 'website:model_unavailable')
        return [], status

    # Phase A: free fetches, concurrent. Workers touch no ledger and no budget.
    workers = max(1, min(tp['max_concurrent'], len(accounts) or 1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        gathered = list(pool.map(lambda a: gather_pages(a, fetch=fetch, config=config,
                                                        home=homes.get(a.domain)), accounts))

    # Phase B: flags and the paid Exa fallback, main thread, input order.
    ready: list[tuple[Account, list[Page]]] = []
    hosts: dict[str, set[str]] = {}
    for account, (pages, info) in zip(accounts, gathered):
        row = site_row_id(account)
        hosts[account.domain] = {account.domain, info['final_host']}
        if info['redirected']:
            website_stage.flag(row, 'website:redirected', detail=info['final_host'])
        if info['errors']:
            website_stage.flag(row, 'website:fetch_errors', detail=str(info['errors']))
        if not pages:
            if not exa_key:
                stop(account, 'website:exa_failed', 'EXA_API_KEY not set')
                continue
            if budget.would_exceed('exa_search'):
                stop(account, 'website:budget_exceeded', 'exa_search')
                continue
            try:
                pages, usd = exa_search(account, transport=exa_transport, config=config,
                                        api_key=exa_key, final_host=info['final_host'],
                                        name=exa_names.get(account.domain))
            except ExaFailed as error:
                stop(account, 'website:exa_failed', str(error)[:200])
                continue
            budget.charge('exa_search', usd=usd if usd is not None else budget.estimate('exa_search'))
            website_stage.flag(row, 'website:exa_used')
            if not pages:
                # bug 14: a site that answered nothing was never looked at
                stop(account, 'website:unreadable' if info['unreadable'] else 'website:no_team_page',
                     str(info['errors']) if info['unreadable'] else '')
                continue
        ready.append((account, pages))

    # Phase C: extract concurrently, settle in order. The extraction call is
    # never refused by the cap (reach leak 2026-10-09): it costs about $0.003
    # an account, and at a $0.20 cap the LinkedIn pulls of a big account
    # used it all, so the pages were never read and the account came back
    # on every retry. It is still charged.
    jobs: list[tuple[Account, list[Page], str, bool]] = []
    est = budget.estimate('llm_extract')
    for account, pages in ready:
        message, truncated = build_extract_message(account, pages, tp['max_chars'])
        jobs.append((account, pages, message, truncated))

    def extract(message: str):
        try:
            return model.chat(EXTRACT_SYSTEM, message)
        except ModelError as error:
            return error

    replies = []
    if jobs:
        with ThreadPoolExecutor(max_workers=max(1, min(tp['max_concurrent'], len(jobs)))) as pool:
            replies = list(pool.map(extract, [job[2] for job in jobs]))

    records: list[SourceRecord] = []
    for (account, pages, _, truncated), reply in zip(jobs, replies):
        row = site_row_id(account)
        usd = None if isinstance(reply, ModelError) else reply[1]
        budget.charge('llm_extract', usd=usd if usd is not None else est)
        if truncated:
            website_stage.flag(row, 'website:truncated', detail=str(tp['max_chars']))
        if isinstance(reply, ModelError):
            stop(account, 'website:model_error', str(reply)[:200])
            continue
        parsed = parse_json_object(reply[0])
        people = parsed.get('people') if parsed is not None else None
        if not isinstance(people, list):
            stop(account, 'website:model_error', 'reply is not {"people": [...]}')
            continue
        if not people:
            stop(account, 'website:no_people')
            continue
        website_stage.pass_on(row)
        status[account.domain] = 'passed'

        ids = [f'xr:{account.domain}:{i}' for i in range(len(people))]
        extract_stage.arrive(ids)
        page_text = '\n'.join(page.text for page in pages)
        names = {_flat(p['name']) for p in people
                 if isinstance(p, dict) and isinstance(p.get('name'), str) and _flat(p['name'])}
        for xr_id, (person, code) in zip(ids, validate_rows(people, page_text)):
            if code is not None:
                shown = person if not isinstance(person, dict) else \
                    f"{person.get('name')!s} / {person.get('title')!s}"
                extract_stage.stop(xr_id, code, detail=str(shown)[:200])
                continue
            first, last = split_full_name(person['name'])
            page_url = person.get('page') if isinstance(person.get('page'), str) else ''
            flat_name = _flat(person['name'])
            email = site_email(person['name'], first, last,
                               {n for n in names if flat_name not in n and n not in flat_name},
                               page_text, hosts.get(account.domain) or {account.domain})
            records.append(SourceRecord(
                account=account, source='website', first_name=first, last_name=last,
                job_title=person['title'].strip(), linkedin=None, company_match=None,
                page_url=page_url.strip() or pages[0].url, email=email))
            if email:
                extract_stage.flag(xr_id, 'extract:site_email', detail=email)
            extract_stage.pass_on(xr_id)
    return records, status
