"""
Tests for the website source (`teampage.py`) over the find fixture batch
(`fixtures/find/`): every website and extract fixture row lands in exactly
one bucket with its declared reason, and the order of spend is right (no
fetch or Exa before the model check, Exa only when no usual page qualifies,
paths fetched on the redirect target). Stdlib only, no network:

    python3 -m tools.finder.test_teampage

`test_sources.py` covers the same functions on hand-built pages; this file
pins the fixture rows `test_find.py`'s whole-batch run depends on, one
station at a time, so a failure names the station.
"""
from __future__ import annotations

import copy
import os
import sys
import urllib.request


def _no_network(*args, **kwargs):
    raise AssertionError('network call in test')


urllib.request.urlopen = _no_network

from ..ingest.ledger import Ledger  # noqa: E402
from . import find_fixtures  # noqa: E402
from .accounts import load_for_find  # noqa: E402
from .budget import Budget  # noqa: E402
from .config import load as load_config  # noqa: E402
from .http import Page, Response  # noqa: E402
from .model import FixtureModel  # noqa: E402
from .reasons import FIND_FLAGS, FIND_REASONS  # noqa: E402
from . import teampage  # noqa: E402
from .teampage import fetch_home, gather_pages, html_to_text, read_team_pages  # noqa: E402

FAILURES: list[str] = []
_HERE = os.path.dirname(os.path.abspath(__file__))
_FIX = os.path.join(_HERE, 'fixtures', 'find')
CONFIG = load_config()
DOMAINS = ('alpha-pm.com', 'beta-homes.com', 'gamma-rentals.com', 'delta-realty.com')


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


class Recorder:
    """The fixture clients with every fetch and Exa request logged."""

    def __init__(self, **overrides) -> None:
        self.clients = find_fixtures.build_fixture_clients(_FIX, CONFIG)
        self.clients.update(overrides)
        self.fetched: list[str] = []
        self.exa: list[dict] = []
        self._fetch = self.clients['fetch']
        self._exa = self.clients['exa_transport']

    def fetch(self, url: str) -> Page:
        self.fetched.append(url)
        return self._fetch(url)

    def exa_transport(self, url: str, headers: dict, body: dict) -> Response:
        self.exa.append(body)
        return self._exa(url, headers, body)


def accounts():
    clients = find_fixtures.build_fixture_clients(_FIX, CONFIG)
    pairs = load_for_find(clients['attio'], [{'domain': d, 'record_id': None} for d in DOMAINS])
    return [a for _, a in pairs]


def run(rec: Recorder, *, config: dict | None = None, budget: Budget | None = None,
        use_model: bool = True):
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    cfg = config or CONFIG
    records, status = read_team_pages(
        accounts(), ledger.stage('website'), ledger.stage('extract'),
        fetch=rec.fetch, exa_transport=rec.exa_transport, model=rec.clients['model'],
        config=cfg, budget=budget or Budget(cfg['usd_per_run'], cfg['unit_cost_usd']),
        exa_key=rec.clients['exa_key'], use_model=use_model)
    return ledger, records, status


def stage(ledger: Ledger, name: str) -> dict:
    return next(s for s in ledger.to_dict() if s['name'] == name)


def stops(ledger: Ledger, name: str) -> dict[str, tuple[str, str]]:
    return {s['id']: (s['reason'], s['detail']) for s in stage(ledger, name)['stopped']}


def flags(ledger: Ledger, name: str) -> list[tuple[str, str, str]]:
    return [(f['id'], f['reason'], f['detail']) for f in stage(ledger, name)['flags']]


def balanced(label: str, ledger: Ledger) -> None:
    for name in ('website', 'extract'):
        s = stage(ledger, name)
        check(f'{label}: {name} balances', s['arrived'], s['passed'] + len(s['stopped']))
    check(f'{label}: ledger balanced', ledger.balanced(), True)


# ------------------------------------------------------------ the fixture run


def test_fixture_rows() -> None:
    rec = Recorder()
    budget = Budget(CONFIG['usd_per_run'], CONFIG['unit_cost_usd'])
    ledger, records, status = run(rec, budget=budget)
    balanced('fixture', ledger)
    check('site status', status, {'alpha-pm.com': 'passed', 'beta-homes.com': 'passed',
                                  'gamma-rentals.com': 'passed',
                                  'delta-realty.com': 'website:no_team_page'})
    check('website stops', stops(ledger, 'website'),
          {'site:delta-realty.com': ('website:no_team_page', '')})
    check('website flags', flags(ledger, 'website'),
          [('site:beta-homes.com', 'website:redirected', 'betaliving.com'),
           ('site:gamma-rentals.com', 'website:exa_used', ''),
           ('site:delta-realty.com', 'website:exa_used', '')])

    want_extract = {
        'xr:alpha-pm.com:2': ('extract:name_not_on_page', 'Ghost Person / COO'),
        'xr:alpha-pm.com:3': ('extract:title_not_on_page', 'Carl Cash / Chief Strategy Officer'),
        'xr:alpha-pm.com:4': ('extract:incomplete_name', 'Daniel / Co-founder'),
        'xr:alpha-pm.com:5': ('extract:duplicate', 'Ann Able / CEO'),
        'xr:alpha-pm.com:6': ('extract:no_title', 'Pat Blank / '),
        'xr:alpha-pm.com:7': ('extract:name_not_on_page', 'Fake Person / CEO'),
        # a real name with the next card's title: Carl Cash sits between them
        'xr:alpha-pm.com:8': ('extract:title_not_near_name', 'Wendy Web / Chief Financial Officer'),
    }
    check('extract stops', stops(ledger, 'extract'), want_extract)
    ex = stage(ledger, 'extract')
    check('extract: 10 alpha + 1 beta + 2 gamma rows arrive, 6 pass',
          (ex['arrived'], ex['passed']), (13, 6))

    got = [(r.account.domain, r.full_name, r.job_title, r.page_url, r.source, r.linkedin)
           for r in records]
    check('website records', got, [
        ('alpha-pm.com', 'Ann Able', 'CEO', 'https://alpha-pm.com/team', 'website', None),
        ('alpha-pm.com', 'Wendy Web', 'President', 'https://alpha-pm.com/team', 'website', None),
        ('alpha-pm.com', 'Thomas Team', 'Leasing Team Lead', 'https://alpha-pm.com/team',
         'website', None),
        ('beta-homes.com', 'Rita Rent', 'Head of Leasing', 'https://betaliving.com/about',
         'website', None),
        ('gamma-rentals.com', 'Gale Gamma', 'Chief Executive Officer',
         'https://gamma-rentals.com/leadership', 'website', None),
        ('gamma-rentals.com', 'Owen Ops', 'Director of Operations',
         'https://gamma-rentals.com/leadership', 'website', None),
    ])

    check('beta paths fetched on the redirect target, never the input domain',
          [u for u in rec.fetched if 'beta-homes.com' in u], ['https://beta-homes.com/'])
    check('beta /about fetched on betaliving.com', 'https://betaliving.com/about' in rec.fetched,
          True)
    check('Exa asked only for the two accounts with no usual page, restricted to the domain',
          [b['includeDomains'] for b in rec.exa], [['gamma-rentals.com'], ['delta-realty.com']])
    check('Exa asks for the firm by name', rec.exa[0]['query'], 'Gamma Rentals leadership team')
    check('one extraction call per account with pages',
          [c[0] for c in rec.clients['model'].calls], ['extract_people'] * 3)
    check('Exa charged: reported cost for gamma, estimate for delta',
          round(budget.by_kind.get('exa_search', 0.0), 6), 0.015)
    check('extraction charged per call (fixture $0.001)',
          round(budget.by_kind.get('llm_extract', 0.0), 6), 0.003)


def test_alpha_pages() -> None:
    """The nav-only homepage is not kept; the script block never reaches the
    page text the model sees or the literal-copy check reads."""
    rec = Recorder()
    alpha = accounts()[0]
    pages, info = gather_pages(alpha, fetch=rec.fetch, config=CONFIG)
    check('alpha keeps /team only', [p.url for p in pages], ['https://alpha-pm.com/team'])
    check('alpha not redirected', (info['redirected'], info['errors']), (False, 0))
    check('script text stripped', 'Fake Person' in pages[0].text, False)
    check('visible names kept', all(n in pages[0].text for n in ('Ann Able', 'Wendy Web',
                                                                  'Carl Cash')), True)
    check('homepage text has no people words',
          html_to_text(rec._fetch('https://alpha-pm.com/').text),
          'Team Contact\nHomes for rent across the bay.')
    check('usual paths fetched after the homepage', rec.fetched,
          ['https://alpha-pm.com/'] + [f'https://alpha-pm.com{p}'
                                       for p in CONFIG['team_pages']['paths']])
    extract_call = Recorder()
    run(extract_call)
    alpha_msg = extract_call.clients['model'].calls[0][1]
    check('model message carries no script text', 'Fake Person' in alpha_msg, False)
    check('model message starts with the account',
          alpha_msg.splitlines()[:2],
          ['TASK: extract_people', 'ACCOUNT: Alpha Property Management (alpha-pm.com)'])


# --------------------------------------------------------- the stop reasons


def test_model_unavailable_before_any_spend() -> None:
    for label, overrides, use_model in (
            ('unavailable', {'model': FixtureModel(available=False)}, True),
            ('--no-model', {}, False),
            ('no model object', {'model': None}, True)):
        rec = Recorder(**overrides)
        ledger, records, status = run(rec, use_model=use_model)
        check(f'{label}: every site model_unavailable', set(status.values()),
              {'website:model_unavailable'})
        check(f'{label}: four stops', len(stops(ledger, 'website')), 4)
        check(f'{label}: nothing fetched, Exa never asked', (rec.fetched, rec.exa), ([], []))
        check(f'{label}: no records', records, [])
        balanced(label, ledger)


def test_model_error() -> None:
    rec = Recorder(model=FixtureModel(fail=True))
    budget = Budget(CONFIG['usd_per_run'], CONFIG['unit_cost_usd'])
    ledger, records, status = run(rec, budget=budget)
    check('failing model: model_error on every account with pages',
          {d: status[d] for d in DOMAINS},
          {'alpha-pm.com': 'website:model_error', 'beta-homes.com': 'website:model_error',
           'gamma-rentals.com': 'website:model_error', 'delta-realty.com': 'website:no_team_page'})
    check('failing model: nothing extracted', (records, stage(ledger, 'extract')['arrived']),
          ([], 0))
    check('failing model: the call is still charged at the estimate',
          round(budget.by_kind['llm_extract'], 6), round(3 * CONFIG['unit_cost_usd']['llm_extract'], 6))
    balanced('model error', ledger)

    class Garbage(FixtureModel):
        def chat(self, system, user):
            return 'sorry, I cannot', 0.0
    rec = Recorder(model=Garbage())
    ledger, _, status = run(rec)
    check('unparseable reply: model_error', stops(ledger, 'website').get('site:alpha-pm.com'),
          ('website:model_error', 'reply is not {"people": [...]}'))


def test_no_people() -> None:
    rec = Recorder(model=FixtureModel(extract={'beta-homes.com': [
        {'name': 'Rita Rent', 'title': 'Head of Leasing'}]}))
    ledger, records, status = run(rec)
    check('empty extraction: no_people',
          (status['alpha-pm.com'], status['gamma-rentals.com']),
          ('website:no_people', 'website:no_people'))
    check('only beta passes', [r.full_name for r in records], ['Rita Rent'])
    check('page defaults to the first kept page', records[0].page_url,
          'https://betaliving.com/about')
    balanced('no people', ledger)


def test_exa_failed() -> None:
    rec = Recorder(exa_key=None)
    ledger, _, status = run(rec)
    check('no Exa key: exa_failed only where no usual page qualified',
          {d: status[d] for d in DOMAINS},
          {'alpha-pm.com': 'passed', 'beta-homes.com': 'passed',
           'gamma-rentals.com': 'website:exa_failed', 'delta-realty.com': 'website:exa_failed'})
    check('no Exa key: detail', stops(ledger, 'website')['site:gamma-rentals.com'],
          ('website:exa_failed', 'EXA_API_KEY not set'))
    check('no Exa key: Exa never asked', rec.exa, [])
    balanced('exa key', ledger)

    secret = 'sk-exa-secret-123'

    def credits(url, headers, body):
        text = f'{{"error": "NO_MORE_CREDITS for key {secret}"}}'
        return Response(status=402, body=None, text=text)
    rec = Recorder(exa_key=secret, exa_transport=credits)
    ledger, _, status = run(rec)
    reason, detail = stops(ledger, 'website')['site:gamma-rentals.com']
    check('Exa out of credits: exa_failed', (reason, detail.startswith('credits')),
          ('website:exa_failed', True))
    check('Exa error detail never carries the key', secret in detail, False)


def test_budget_exceeded() -> None:
    rec = Recorder()
    budget = Budget(0.0, CONFIG['unit_cost_usd'])
    ledger, records, status = run(rec, budget=budget)
    got = stops(ledger, 'website')
    check('zero cap: Exa refused before the call',
          (got['site:gamma-rentals.com'], got['site:delta-realty.com']),
          (('website:budget_exceeded', 'exa_search'), ('website:budget_exceeded', 'exa_search')))
    check('zero cap: no Exa call made', rec.exa, [])
    # reach leak 2026-10-09: the ~$0.003 extraction is never refused by the
    # cap, so a big account whose pulls spent it still has its pages read
    check('zero cap: extraction still runs on the pages already fetched',
          (status['alpha-pm.com'], status['beta-homes.com']), ('passed', 'passed'))
    check('zero cap: one extraction call each', [c[0] for c in rec.clients['model'].calls],
          ['extract_people'] * 2)
    check('zero cap: the extraction is still charged',
          round(budget.by_kind.get('llm_extract', 0.0), 6), 0.002)
    check('zero cap: free fetches still happen', bool(rec.fetched), True)
    balanced('budget', ledger)


def test_flags_fetch_errors_and_truncated() -> None:
    rec = Recorder()
    base = rec.fetch

    def flaky(url: str) -> Page:
        if url == 'https://alpha-pm.com/about':
            rec.fetched.append(url)
            return Page(status=503, url=url, text='', content_type='text/html')
        return base(url)
    rec.fetch = flaky
    cfg = copy.deepcopy(CONFIG)
    cfg['team_pages']['max_chars'] = 120
    ledger, records, status = run(rec, config=cfg)
    got = flags(ledger, 'website')
    check('a 503 path is a fetch error', ('site:alpha-pm.com', 'website:fetch_errors', '1') in got,
          True)
    check('a long page is truncated', ('site:alpha-pm.com', 'website:truncated', '120') in got,
          True)
    check('flags never stop the site', status['alpha-pm.com'], 'passed')
    check('the literal check still reads the whole page',
          [r.full_name for r in records if r.account.domain == 'alpha-pm.com'],
          ['Ann Able', 'Wendy Web', 'Thomas Team'])
    balanced('flags', ledger)


def test_homepage_reused_and_site_name_query() -> None:
    """C9: the identity station's homepage is never fetched again, and the
    Exa site search asks for the site's own name where the identity station
    is fixing the Attio name (and for the Attio name everywhere else)."""
    rec = Recorder()
    homes = {d: fetch_home(a, fetch=rec.fetch) for d, a in zip(DOMAINS, accounts())}
    rec.fetched.clear()
    ledger = Ledger('finder', FIND_REASONS, FIND_FLAGS)
    _records, status = read_team_pages(
        accounts(), ledger.stage('website'), ledger.stage('extract'), fetch=rec.fetch,
        exa_transport=rec.exa_transport, model=rec.clients['model'], config=CONFIG,
        budget=Budget(CONFIG['usd_per_run'], CONFIG['unit_cost_usd']),
        exa_key=rec.clients['exa_key'], homes=homes,
        exa_names={'gamma-rentals.com': 'Gamma Living Co'})
    check('no homepage fetched a second time',
          [u for u in rec.fetched if u.endswith('/') and u.count('/') == 3], [])
    check('same answers as fetching the homepage here', status['beta-homes.com'], 'passed')
    check('Exa asks for the site name where the name is being fixed',
          [(b['includeDomains'][0], b['query']) for b in rec.exa],
          [('gamma-rentals.com', 'Gamma Living Co leadership team'),
           ('delta-realty.com', 'Delta Realty leadership team')])
    balanced('homes', ledger)


# ------------------------------------------- reach leaks + bug 14 (2026-10-09)

_LINK_HOME = ('<html><body><nav>'
              '<a href="/about-us/meet-team">Meet the team</a> '
              '<a href="https://www.alpha-pm.com/property-management?x=1#top">Services</a> '
              '<a href="/team/">Team</a> '                           # a usual path
              '<a href="https://other-pm.com/our-team">Elsewhere</a> '  # another host
              '<a href="/files/team.pdf">Team PDF</a> '
              '<a href="/agents">Agents</a> <a href="/staff-directory">Staff</a> '
              '<a href="/about-us/meet-team">Meet us</a> <a href="/contact">Contact</a>'
              '</nav><p>Homes for rent.</p></body></html>')


def _link_fetch(rec: Recorder):
    pages = {
        'https://alpha-pm.com/': _LINK_HOME,
        'https://alpha-pm.com/about-us/meet-team': '<h1>Meet the team</h1><h3>Ann Able</h3><p>CEO</p>',
        'https://alpha-pm.com/agents': '<h3>Lee Lead</h3><p>Director of Leasing</p>',
        'https://alpha-pm.com/staff-directory': '<p>Our staff are here to help.</p>',
    }

    def fetch(url: str) -> Page:
        rec.fetched.append(url)
        if url in pages:
            return Page(status=200, url=url, text=pages[url], content_type='text/html')
        return rec._fetch(url)
    return fetch


def test_home_links() -> None:
    """Reach leak 2026-10-09: the homepage's own team links outside the
    usual paths are read (at most 3, same host, a people word in the path,
    "management" last), through the same keyword filter and extraction."""
    rec = Recorder()
    rec.fetch = _link_fetch(rec)
    alpha = accounts()[0]
    pages, info = gather_pages(alpha, fetch=rec.fetch, config=CONFIG)
    usual = [f'https://alpha-pm.com{p}' for p in CONFIG['team_pages']['paths']]
    check('home links fetched after the usual paths, strongest word first, 3 at most',
          rec.fetched, ['https://alpha-pm.com/'] + usual + [
              'https://alpha-pm.com/about-us/meet-team', 'https://alpha-pm.com/staff-directory',
              'https://alpha-pm.com/agents'])
    check('linked pages with people words kept, keyword filter still applies',
          [p.url for p in pages],
          ['https://alpha-pm.com/team', 'https://alpha-pm.com/about-us/meet-team',
           'https://alpha-pm.com/agents'])
    check('a 404 is an answer: not unreadable', (info['errors'], info['unreadable']), (0, False))

    rec = Recorder(model=FixtureModel(extract={'alpha-pm.com': [
        {'name': 'Ann Able', 'title': 'CEO'}, {'name': 'Lee Lead', 'title': 'Director of Leasing'}]}))
    rec.fetch = _link_fetch(rec)
    ledger, records, status = run(rec)
    check('the linked pages reach extraction',
          [(r.full_name, r.job_title) for r in records if r.account.domain == 'alpha-pm.com'],
          [('Ann Able', 'CEO'), ('Lee Lead', 'Director of Leasing')])
    check('no Exa where a linked page qualified', [b['includeDomains'] for b in rec.exa],
          [['gamma-rentals.com'], ['delta-realty.com']])
    balanced('home links', ledger)


def test_unreadable_site() -> None:
    """Bug 14: every fetch on a site got no answer (or was blocked), and Exa
    found nothing: website:unreadable (a failure, searched again), never
    website:no_team_page. Delta's 404s are answers and stay no_team_page."""
    for label, code in (('no answer', 0), ('blocked', 403), ('server error', 503)):
        rec = Recorder()
        base = rec.fetch

        def dead(url: str, code=code, base=base) -> Page:
            if 'alpha-pm.com' in url:
                rec.fetched.append(url)
                return Page(status=code, url=url, text='', content_type='text/html')
            return base(url)
        rec.fetch = dead
        ledger, records, status = run(rec)
        reason, detail = stops(ledger, 'website')['site:alpha-pm.com']
        check(f'{label}: unreadable, detail counts the failed fetches', (reason, int(detail) > 0),
              ('website:unreadable', True))
        check(f'{label}: Exa still asked first', rec.exa[0]['includeDomains'], ['alpha-pm.com'])
        check(f'{label}: a 404-only site is still no_team_page', status['delta-realty.com'],
              'website:no_team_page')
        balanced(label, ledger)


# ------------------------------------------------- printed emails (2026-10-08)

_EMAIL_PAGE = os.path.join(_FIX, 'team_emails.html')
_HARBOR = [('Jane Doe', 'President'), ('Mark Ruiz', 'Director of Leasing'),
           ('Lisa Park', 'Leasing Manager'), ('Tom Hale', 'Leasing Agent'),
           ('Ben Cole', 'Leasing Agent'), ('Amy West', 'Leasing Agent'),
           ('Sara Lin', 'Operations Manager'), ('Dave Kim', 'Chief Operating Officer')]


def test_site_email_rules() -> None:
    """team_emails.html: one card per rule. Only a person's own address,
    printed next to them, at the firm's domain, is kept."""
    with open(_EMAIL_PAGE) as f:
        text = html_to_text(f.read())
    check('mailto behind "Email Jane" is in the text, query cut',
          'jane.doe@harborres.com' in text and '?subject' not in text, True)
    check('Cloudflare-obfuscated address decoded', 'mark.ruiz@harborres.com' in text, True)
    check('the placeholder text is gone', '[email' in text, False)
    check('script text never read', text.count('jane.doe@harborres.com'), 1)
    names = {teampage._flat(n) for n, _ in _HARBOR}
    got = {}
    for name, _title in _HARBOR:
        first, last = name.split()
        flat = teampage._flat(name)
        got[name] = teampage.site_email(name, first, last, {n for n in names if n != flat},
                                        text, {'harborres.com'})
    check('kept and refused, card by card', got, {
        'Jane Doe': 'jane.doe@harborres.com',     # mailto link
        'Mark Ruiz': 'mark.ruiz@harborres.com',   # Cloudflare span
        'Lisa Park': None,                        # leasing@ is a shared inbox
        'Tom Hale': None,                         # gmail.com is not the firm's domain
        'Ben Cole': None,                         # the address next to Ben is Amy's
        'Amy West': 'amy.west@harborres.com',     # her own address, one card up
        'Sara Lin': None,                         # two addresses: no answer
        'Dave Kim': None,                         # dkim@ is in the footer, far away
    })
    check('role locals', [teampage.is_role_local(x) for x in
                          ('info', 'leasing', 'Office', 'leasing.office2', 'rentals2', 'jdoe')],
          [True, True, True, True, True, False])
    check('name fits', [teampage.fits_name(x, 'Ann', 'Able') for x in
                        ('ann.able', 'aable', 'a.able', 'anna', 'able', 'joanne.smith', 'able.a')],
          [True, True, True, True, False, False, True])


def test_read_team_pages_keeps_site_email() -> None:
    """alpha-pm.com/team prints Ann's address behind a mailto link and
    Wendy's as text; Thomas sits next to leasing@ and the footer has info@."""
    ledger, records, _ = run(Recorder())
    emails = {r.full_name if hasattr(r, 'full_name') else f'{r.first_name} {r.last_name}': r.email
              for r in records if r.account.domain == 'alpha-pm.com'}
    check('alpha emails', emails, {'Ann Able': 'ann.able@alpha-pm.com',
                                   'Wendy Web': 'wendy@alpha-pm.com', 'Thomas Team': None})
    check('every other record has no email',
          [r.email for r in records if r.account.domain != 'alpha-pm.com' and r.email], [])
    site_flags = sorted(d for _, reason, d in flags(ledger, 'extract')
                        if reason == 'extract:site_email')
    check('extract:site_email flags', site_flags, ['ann.able@alpha-pm.com', 'wendy@alpha-pm.com'])
    balanced('site emails', ledger)


TESTS = (
    test_fixture_rows, test_alpha_pages, test_homepage_reused_and_site_name_query, test_model_unavailable_before_any_spend,
    test_model_error, test_no_people, test_exa_failed, test_budget_exceeded,
    test_flags_fetch_errors_and_truncated, test_site_email_rules,
    test_read_team_pages_keeps_site_email, test_home_links, test_unreadable_site,
)


def main() -> int:
    for fn in TESTS:
        try:
            fn()
        except Exception as error:  # one broken test must not hide the others
            FAILURES.append(f'{fn.__name__} raised {type(error).__name__}: {error}')
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} team page tests passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
