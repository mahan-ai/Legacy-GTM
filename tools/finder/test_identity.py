"""
Tests for the identity station (contract C8, `identity.py`) and its find
integration (C9): every name rule on homepages built from the 2026-10-05
proof accounts, the LinkedIn rules, the repair on empty, the label text, and
the free `identity` command. Stdlib only, no network (urlopen is replaced
before anything runs), every run into a temporary directory:

    python3 -m tools.finder.test_identity

The fixture batch is `fixtures/identity/` (nine accounts: six real names
from the proof run, Artisan and CCL with their real wrong LinkedIn pages and
Exa answers, and one synthetic account for the one-repair rule). The Exa
answers follow Exa's search response (`results[].url/title/text`,
`costDollars.total`); the spec quotes only what they returned live:
artisanproperties.com -> `artisan-properties`, cclmanagement.com ->
`cci-management`.
"""
from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import sys
import tempfile
import urllib.request


def _no_network(*args, **kwargs):
    raise AssertionError('network call in test')


urllib.request.urlopen = _no_network

from . import __main__ as cli  # noqa: E402
from . import find as find_mod  # noqa: E402
from . import find_fixtures  # noqa: E402
from . import identity as idm  # noqa: E402
from .accounts import _find_account_from_record  # noqa: E402
from .config import load as load_config  # noqa: E402
from .http import Page, Response  # noqa: E402
from .models import Account  # noqa: E402

FAILURES: list[str] = []
_HERE = os.path.dirname(os.path.abspath(__file__))
_FIX = os.path.join(_HERE, 'fixtures', 'identity')
_ACCOUNTS_TXT = os.path.join(_FIX, 'accounts.txt')
CONFIG = load_config()


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _quiet(fn, *args, **kwargs):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        result = fn(*args, **kwargs)
    return result, out.getvalue(), err.getvalue()


def _load(name: str):
    with open(os.path.join(_FIX, name)) as f:
        return json.load(f)


PAGES = _load('pages.json')
RECORDS = {r['values']['domains'][0]['domain']: r for r in _load('accounts.json')}
EXA = _load('exa_company.json')


def home(domain: str) -> Page | None:
    entry = PAGES.get(f'https://{domain}/')
    return Page(status=entry['status'], url=entry['url'], text=entry['html']) if entry else None


def fixture_account(domain: str) -> Account:
    return _find_account_from_record(RECORDS[domain], domain)


def account(domain: str, name: str, linkedin: str | None = None) -> Account:
    return Account(record_id='r', name=name, domain=domain, linkedin=linkedin, employee_range=None,
                   sub_niche=[], sweep_state=None, catch_all=None, email_convention=None)


def html_page(html: str, url: str = 'https://x.com/') -> Page:
    return Page(status=200, url=url, text=html)


# ------------------------------------------------------------ name rules


# (attio name, domain, want action, want site name, want source)
REAL_CASES = (
    ('Highland Ridge Apartments', 'irtliving.com', 'write', 'IRT Living', 'og_site_name'),
    ('The Parq at Cross Creek', 'robbinspropertyllc.com', 'write',
     'Robbins Property Associates, LLC', 'json_ld'),
    ('Coldwell Banker Realty Rental Division-Hyde Park', 'chicagoapartmentfinders.com', 'write',
     'Chicago Apartment Finders', 'og_site_name'),
    ('Mosaic Campus Apartments', 'archwaycommunities.org', 'write', 'Archway Communities', 'title'),
    ('Robbins Property Associates LLC', 'robbinspropertyllc.com', 'keep',
     'Robbins Property Associates, LLC', 'json_ld'),
    # beaufort is a place: the only segment holding it is the service phrase
    # "Property Management in Beaufort SC", which the rule drops, so no site
    # name verifies; the title writes the Attio name, so it is kept.
    ('Middleton Street Property Management LLC', 'beaufort.rent', 'keep',
     'Middleton Street Property Management', 'title'),
    ('Vision Real Estate & Property Management', 'realestate-elevated.com', 'unverified',
     'Emily Kelley', 'title'),
)


def test_real_name_cases() -> None:
    for attio_name, domain, action, site_name, source in REAL_CASES:
        got = idm.site_identity(account(domain, attio_name), home(domain))
        check(f'{attio_name} / {domain}', (got.name_action, got.site_name, got.name_source),
              (action, site_name, source))
        check(f'{attio_name}: attio name kept as read', got.attio_name, attio_name)
    write = idm.site_identity(account('irtliving.com', 'Highland Ridge Apartments'),
                              home('irtliving.com'))
    check('write detail says why', write.detail,
          "attio name shares no word with 'irtliving'; the site's og_site_name does")
    beaufort = idm.site_identity(account('beaufort.rent', 'Middleton Street Property Management LLC'),
                                 home('beaufort.rent'))
    check('beaufort: the dropped service phrase is the one that would have verified',
          (idm.name_verified('Property Management in Beaufort SC', 'beaufort.rent'),
           [c[0] for c in idm.site_candidates(home('beaufort.rent').text, 'beaufort.rent')]),
          (True, ['Middleton Street Property Management']))
    check('beaufort: kept because the site writes the Attio name, says so', beaufort.detail,
          "attio name shares no word with 'beaufort'; the site's title carries it")
    kelley = idm.site_identity(account('realestate-elevated.com', 'Vision Real Estate & Property '
                                       'Management'), home('realestate-elevated.com'))
    check("'Home - Emily Kelley': Home dropped, the person's name is not verified",
          idm.site_candidates(home('realestate-elevated.com').text, 'realestate-elevated.com'),
          [('Emily Kelley', 'title')])
    check('Emily Kelley is never written', kelley.name_action, 'unverified')


def test_verification() -> None:
    cases = (
        ('IRT Living', 'irtliving.com', True),               # run-together: irt
        ('BMG', 'texasbmg.com', True),                       # run-together: bmg
        ('Robbins Property Associates LLC', 'robbinspropertyllc.com', True),
        ('Alpha Property Management', 'alpha-pm.com', True),
        ('Highland Ridge Apartments', 'irtliving.com', False),
        ('The Parq at Cross Creek', 'robbinspropertyllc.com', False),
        ('Coldwell Banker Realty Rental Division-Hyde Park', 'chicagoapartmentfinders.com', False),
        ('Mosaic Campus Apartments', 'archwaycommunities.org', False),
        ('Property Management Inc', 'chesapeakepropertymanagement.com', False),  # stop words only
        ('Vision Real Estate & Property Management', 'realestate-elevated.com', False),
        ('3L Living', '3lliving.com', False),                # '3l' is too short, living a stop word
        ('1st Choice Property Management', '1stchoiceinc.com', True),
        (None, 'irtliving.com', False),
        # A word buried inside a longer word of the domain is not a match
        # (review 2026-10-05: 'Apply Now' verified through snowdenproperties).
        ('Apply Now', 'snowdenproperties.com', False),
        ('New Homes', 'renewinginc.com', False),
        # A word next to an industry word, or at either end, still is (live
        # acceptance names, 2026-10-05).
        ('First Choice Management Group', '1stchoiceinc.com', True),   # choice | inc
        ('Atrium Management Company', 'meetatrium.com', True),         # ends the label
        ('Magnolia Property Company', 'liveatmagnolia.com', True),
        ('New Hope Housing', 'newhopehousing.com', True),
        ('Hope', 'newhopehousing.com', True),                           # hope | housing
        ('CENTURY 21 Northwest Realty', 'c21northwest.com', True),
    )
    for name, domain, want in cases:
        check(f'verified: {name} / {domain}', idm.name_verified(name, domain), want)
    check('label drops the TLD', [idm.domain_label(d) for d in
                                  ('beaufort.rent', 'alpha-pm.com', 'raleighproperty.management')],
          ['beaufort', 'alphapm', 'raleighproperty'])
    check('tokens: 3+ characters, no stop words',
          idm.name_tokens('The Parq at Cross Creek Apartments, LLC'), ['parq', 'cross', 'creek'])


def test_candidates() -> None:
    d = 'robbinspropertyllc.com'
    page = ('<html><head><title>Welcome to Robbins Property Associates – Beaufort, SC</title>'
            '<meta property="og:site_name" content="robbinspropertyllc.com"></head>'
            '<body><svg><title>Logo</title></svg></body></html>')
    check('"Welcome to" stripped, a place dropped, domain-text og dropped, first <title> only',
          idm.site_candidates(page, d), [('Robbins Property Associates', 'title')])
    check('all-lowercase domain text is not a name',
          idm.site_candidates('<meta property="og:site_name" content="robbinspropertyllc">', d), [])
    check('a URL is not a name',
          idm.site_candidates('<title>https://robbinspropertyllc.com/</title>', d), [])
    check('generic page names dropped',
          idm.site_candidates('<title>Home | Homepage | Welcome | Official Site</title>', d), [])
    check('a service phrase is dropped',
          idm.site_candidates('<title>Apartments for Rent near Tampa</title>', d), [])
    long_name = 'Robbins ' + 'x' * 80
    check('over 80 characters is not a name',
          idm.site_candidates(f'<title>{long_name}</title>', d), [])
    check('entities read as text',
          idm.site_candidates('<title>Robbins &amp; Sons</title>', d), [('Robbins & Sons', 'title')])
    ld = ('<script type="application/ld+json">{broken</script>'
          '<script type="application/ld+json">[{"@type":["Organization","Thing"],'
          '"name":"Robbins &amp; Co"},{"@type":"Person","name":"Rob Robbins"},'
          '{"@type":"WebSite","name":"Robbins Site"},'
          '{"@type":"RealEstateAgent","name":"Robbins Realty"}]</script>')
    check('JSON-LD: org-type names only, broken blocks skipped',
          idm.site_candidates(ld, d), [('Robbins & Co', 'json_ld'), ('Robbins Realty', 'json_ld')])
    check('og:site_name split like a title',
          idm.site_candidates('<meta property="og:site_name" content="Robbins | Property Management">',
                              d), [('Robbins', 'og_site_name'),
                                   ('Property Management', 'og_site_name')])

    # Two live homepages from the 2026-10-05 acceptance run (heads as served).
    raleigh = html_page(
        '<title>Property Management Raleigh NC - Quality Rental Management</title>'
        '<meta property="og:site_name" content="KRS Property Management North Carolina">'
        '<script type="application/ld+json">{"@context":"https://schema.org",'
        '"@type":"RealEstateAgent","name":"KRS Property Management North Carolina"}</script>')
    got = idm.site_identity(account('raleighproperty.management', 'KRS Property Management'),
                            raleigh)
    check('industry words before a place are not a name, and the site writing the Attio name '
          'keeps it: "KRS Property Management" is never replaced',
          (got.name_action, got.site_name, [c[0] for c in idm.site_candidates(
              raleigh.text, 'raleighproperty.management')]),
          ('keep', 'KRS Property Management North Carolina',
           ['KRS Property Management North Carolina', 'Quality Rental Management']))
    bmg = html_page(
        '<title>Texas Property Management Company | BMG Texas</title>'
        '<meta property="og:site_name" content="Bay Management Group Texas">'
        '<script type="application/ld+json">{"@context":"https://schema.org",'
        '"@type":"LocalBusiness","name":"Bay Property Management Group"}</script>')
    check('texasbmg: the og name is a name, not "Bay" + a state; "Texas Property Management '
          'Company" is a phrase',
          idm.site_candidates(bmg.text, 'texasbmg.com'),
          [('Bay Management Group Texas', 'og_site_name'),
           ('Bay Property Management Group', 'json_ld'), ('BMG Texas', 'title')])
    got = idm.site_identity(account('texasbmg.com', 'Bay Property Management Group Austin'), bmg)
    check('texasbmg: the site writes the Attio firm (Bay), so its full name is never shortened '
          'to "BMG Texas"', (got.name_action, got.site_name, got.name_source),
          ('keep', 'Bay Management Group Texas', 'og_site_name'))
    got = idm.site_identity(account('texasbmg.com', 'Highland Ridge Apartments'), bmg)
    check('texasbmg with a building name in Attio: the og name is written, in spec order',
          (got.name_action, got.site_name, got.name_source),
          ('write', 'Bay Management Group Texas', 'og_site_name'))
    for place in ('Beaufort SC', 'Chicago, IL', 'Denver, Colorado', 'Raleigh, North Carolina',
                  'The Woodlands, TX', 'Property Management Raleigh NC',
                  'Property Management Raleigh', 'Texas Property Management Company',
                  'North Carolina Property Management'):
        check(f'a place is not a name: {place}', idm.site_candidates(f'<title>{place}</title>',
                                                                     'x.com'), [])
    for name in ('Bay Management Group Texas', 'Summit Property Management Texas', 'BMG Texas',
                 'KRS Property Management North Carolina', 'Live Oak Properties'):
        check(f'a name is not a place: {name}', idm.site_candidates(f'<title>{name}</title>',
                                                                    'x.com'), [(name, 'title')])

    no_name = account('irtliving.com', 'irtliving.com')
    got = idm.site_identity(no_name, home('irtliving.com'))
    check('an Attio name that is only the domain counts as no name -> write',
          (got.attio_name, got.name_action, got.site_name), (None, 'write', 'IRT Living'))
    check('label text falls back to the domain-name', idm.label_account_text(no_name, got),
          'irtliving.com, which calls itself IRT Living on its website (irtliving.com)')

    for page_, why in ((None, 'not fetched'), (Page(status=0, url='https://x/', text=''), '0'),
                       (Page(status=403, url='https://x/', text='<title>IRT Living</title>'), '403')):
        got = idm.site_identity(account('irtliving.com', 'Highland Ridge Apartments'), page_)
        check(f'homepage {why}: unverified, says why', (got.name_action, got.site_name, got.detail),
              ('unverified', None,
               f"homepage not read ({why}); attio name shares no word with 'irtliving'"))
        got = idm.site_identity(account('irtliving.com', 'IRT Living'), page_)
        check(f'homepage {why}: a verified Attio name is kept', got.name_action, 'keep')


def test_review_cases() -> None:
    """The adversarial review of 2026-10-05, each case reproduced as a
    `write` before the fix. (domain, attio name, homepage head, want
    action, want site name)."""
    ld = '<script type="application/ld+json">{{"@type":"RealEstateAgent","name":"{}"}}</script>'
    cases = (
        # A city in the domain verified an SEO title over a right Attio name;
        # the site writing the Attio name keeps it.
        ('raleighproperty.management', 'KRS Property Management',
         '<title>Raleigh Property Management | KRS Property Management</title>',
         'keep', 'KRS Property Management'),
        ('raleighproperty.management', 'KRS Property Management',
         '<title>Property Management Raleigh | KRS Property Management</title>',
         'keep', 'KRS Property Management'),
        ('raleighproperty.management', 'KRS Property Management',
         '<title>Property Management Raleigh</title>', 'unverified', None),
        ('beaufort.rent', 'Middleton Street Property Management LLC',
         '<title>Beaufort Property Management | Middleton Street Property Management</title>',
         'keep', 'Middleton Street Property Management'),
        ('austinrentals.com', 'Lone Star Realty',
         '<title>Austin Rentals | Lone Star Realty</title>', 'keep', 'Lone Star Realty'),
        ('denverpm.com', 'Smith Property Management',
         '<title>Denver Metro Property Management | Smith</title>', 'keep', 'Smith'),
        ('jkrsi.com', 'JK Residential Services Inc', '<title>JK Residential Services Inc</title>',
         'keep', 'JK Residential Services Inc'),
        # A declared name may start with industry words; only a title's may not
        # (619rental.com, live 2026-10-05).
        ('619rental.com', 'Property Management Executives',
         '<meta property="og:site_name" content="Property Management Executives">'
         '<title>Property Management Executives</title>', 'keep', 'Property Management Executives'),
        # A person's name verified through a founder's surname and came first.
        ('kelleyrealty.com', 'Oak Park Apartments', ld.format('Emily Kelley') +
         '<title>Kelley Realty</title>', 'write', 'Kelley Realty'),
        ('smithrealtygroup.com', 'Oak Park Apartments',
         '<title>John Smith, Broker | Smith Realty Group</title>', 'write', 'Smith Realty Group'),
        ('kelleyrealty.com', 'Oak Park Apartments', ld.format('Emily Kelley'),
         'unverified', 'Emily Kelley'),
        # A call to action verified through a word buried in the domain.
        ('snowdenproperties.com', 'The Willows Apartments',
         '<title>Apply Now | Snowden Properties</title>', 'write', 'Snowden Properties'),
        ('snowdenproperties.com', 'The Willows Apartments', '<title>Apply Now</title>',
         'unverified', 'Apply Now'),
        ('newportproperties.com', 'The Willows Apartments', '<title>New Listings</title>',
         'unverified', 'New Listings'),
    )
    for domain, attio_name, head, action, site_name in cases:
        got = idm.site_identity(account(domain, attio_name), html_page(head))
        check(f'review: {domain} / {attio_name} / {head[-60:]}', (got.name_action, got.site_name),
              (action, site_name))
    got = idm.site_identity(account('kelleyrealty.com', 'Oak Park Apartments'),
                            html_page(ld.format('Emily Kelley')))
    check('a verifying name that is not a firm says so', got.detail,
          "attio name shares no word with 'kelleyrealty'; 'Emily Kelley' does but reads as a "
          "person or a phrase, not a firm")


# ------------------------------------------------------------ LinkedIn rules


def test_linkedin_rules() -> None:
    attio = idm.site_identity(fixture_account('irtliving.com'), home('irtliving.com'))
    check('Attio page used, homepage link equal to it', (attio.linkedin, attio.linkedin_source,
                                                          attio.linkedin_action, attio.attio_linkedin),
          ('https://www.linkedin.com/company/independence-realty-trust', 'attio', 'keep',
           'https://www.linkedin.com/company/independence-realty-trust'))
    chicago = idm.site_identity(fixture_account('chicagoapartmentfinders.com'),
                                home('chicagoapartmentfinders.com'))
    check('no Attio page, one homepage link: the pulls use it',
          (chicago.linkedin, chicago.linkedin_source, chicago.linkedin_action),
          ('https://www.linkedin.com/company/chicago-apartment-finders', 'homepage', 'write'))
    none = idm.site_identity(fixture_account('archwaycommunities.org'),
                             home('archwaycommunities.org'))
    check('no Attio page, no link: none', (none.linkedin, none.linkedin_source,
                                           none.linkedin_action), (None, None, 'none'))
    two = html_page('<a href="https://www.linkedin.com/company/a-co">x</a>'
                    '<a href="https://linkedin.com/company/b-co/">y</a>')
    got = idm.site_identity(account('acme.com', 'Acme Co'), two)
    check('two distinct homepage links: neither used', (got.linkedin, got.linkedin_action),
          (None, 'none'))
    check('two distinct links: detail says so', got.detail,
          'homepage links 2 company pages, none used')
    same = html_page('<a href="https://www.linkedin.com/company/A-Co/">x</a>'
                     '<a href="http://uk.linkedin.com/company/a-co?trk=footer">y</a>')
    check('one page written two ways is one link', idm.company_links(same.text),
          ['https://www.linkedin.com/company/A-Co'])
    other = idm.site_identity(account('acme.com', 'Acme Co',
                                      'https://www.linkedin.com/company/old-co'),
                              html_page('<a href="https://www.linkedin.com/company/a-co">x</a>'))
    check('an Attio page wins in a normal run; the other link is noted',
          (other.linkedin, other.linkedin_action, other.detail),
          ('https://www.linkedin.com/company/old-co', 'keep',
           'homepage links https://www.linkedin.com/company/a-co'))
    check('JSON-escaped links are read', idm.company_links(
        '"sameAs":["https:\\/\\/www.linkedin.com\\/company\\/irt-living\\/"]'),
        ['https://www.linkedin.com/company/irt-living'])
    check('slug compare: case, scheme, www and trailing slash ignored',
          idm.same_page('https://www.linkedin.com/company/CCI-Management/',
                        'linkedin.com/company/cci-management'), True)
    check('different slugs differ', idm.same_page('https://www.linkedin.com/company/atesian-properties',
                                                  'https://www.linkedin.com/company/artisan-properties'),
          False)
    check('nothing is never the same page', idm.same_page(None, None), False)


# ------------------------------------------------------------ repair


class FakeExa:
    """Answers the company search from fixtures/identity/exa_company.json,
    keyed by the query; records every request."""

    def __init__(self, answers: dict | None = None) -> None:
        self.answers = EXA if answers is None else answers
        self.calls: list[tuple[str, dict, dict]] = []

    def __call__(self, url: str, headers: dict, body: dict) -> Response:
        self.calls.append((url, headers, body))
        entry = self.answers.get(body.get('query'))
        if entry is None:
            return Response(status=200, body={'results': []}, text='{"results": []}')
        return Response(status=entry['status'], body=entry['body'], text=json.dumps(entry['body']))


def test_repair_unit() -> None:
    exa = FakeExa()
    artisan = fixture_account('artisanproperties.com')
    before = idm.site_identity(artisan, home('artisanproperties.com'))
    after, usd = idm.repair_linkedin(artisan, before, home('artisanproperties.com'), transport=exa,
                                     api_key='exa-SECRET', config=CONFIG)
    check('artisan: Exa names a new page', (after.linkedin, after.linkedin_source,
                                            after.linkedin_action, usd),
          ('https://www.linkedin.com/company/artisan-properties', 'exa', 'write', 0.007))
    check('artisan: the result on linkedin.com (Atesian) is never read',
          'atesian' in after.linkedin, False)
    check('the company search is the spec body, key in the header only', exa.calls[0], (
        'https://api.exa.ai/search', {'x-api-key': 'exa-SECRET'},
        {'query': 'artisanproperties.com', 'category': 'company', 'numResults': 3,
         'contents': {'text': {'maxCharacters': 1500}}}))
    check('artisan: the Attio page is kept as attio_linkedin', after.attio_linkedin,
          'https://www.linkedin.com/company/atesian-properties')

    ccl = fixture_account('cclmanagement.com')
    before = idm.site_identity(ccl, home('cclmanagement.com'))
    after, usd = idm.repair_linkedin(ccl, before, home('cclmanagement.com'), transport=exa,
                                     api_key='exa-SECRET', config=CONFIG)
    check('ccl: Exa names the page already tried (trailing slash in Attio) -> no repair',
          (after.linkedin, after.linkedin_source, after.linkedin_action, usd),
          ('https://www.linkedin.com/company/cci-management/', 'attio', 'keep', 0.007))
    check('ccl: detail says why', after.detail,
          'repair: exa names the page already tried '
          '(https://www.linkedin.com/company/cci-management)')

    oneshot = fixture_account('oneshot-pm.com')
    before = idm.site_identity(oneshot, home('oneshot-pm.com'))
    calls = len(exa.calls)
    after, usd = idm.repair_linkedin(oneshot, before, home('oneshot-pm.com'), transport=exa,
                                     api_key='exa-SECRET', config=CONFIG)
    check('homepage link first, free, no Exa', (after.linkedin, after.linkedin_source, usd,
                                                 len(exa.calls) - calls),
          ('https://www.linkedin.com/company/oneshot-pm', 'homepage', 0.0, 0))

    chicago = fixture_account('chicagoapartmentfinders.com')
    before = idm.site_identity(chicago, home('chicagoapartmentfinders.com'))
    after, usd = idm.repair_linkedin(chicago, before, home('chicagoapartmentfinders.com'),
                                     transport=exa, api_key='k', config=CONFIG)
    check('the homepage link already tried is not a repair: Exa next, the estimate charged',
          (after.linkedin, exa.calls[-1][2]['query'], usd),
          ('https://www.linkedin.com/company/chicago-apartment-finders',
           'chicagoapartmentfinders.com', CONFIG['unit_cost_usd']['exa_company']))

    calls = len(exa.calls)
    after, usd = idm.repair_linkedin(artisan, idm.site_identity(artisan, None), None,
                                     transport=exa, api_key=None, config=CONFIG)
    check('no key (or no budget): no search, nothing spent',
          (after.linkedin, usd, len(exa.calls) - calls, after.detail.endswith(
              'repair: no Exa key or budget')),
          ('https://www.linkedin.com/company/atesian-properties', 0.0, 0, True))

    refused = FakeExa({'artisanproperties.com': {'status': 402, 'body': {'error': 'exa-SECRET'}}})
    after, usd = idm.repair_linkedin(artisan, idm.site_identity(artisan, None), None,
                                     transport=refused, api_key='exa-SECRET', config=CONFIG)
    check('an Exa refusal: no repair, nothing charged, key never in the detail',
          (after.linkedin_action, usd, 'exa-SECRET' in after.detail,
           after.detail.endswith('repair: exa answered 402')), ('keep', 0.0, False, True))


def test_label_account_text() -> None:
    irt = fixture_account('irtliving.com')
    check('write: both names', idm.label_account_text(irt, idm.site_identity(irt, home(irt.domain))),
          'Highland Ridge Apartments, which calls itself IRT Living on its website (irtliving.com)')
    artisan = fixture_account('artisanproperties.com')
    check('keep: the Attio name only',
          idm.label_account_text(artisan, idm.site_identity(artisan, home(artisan.domain))),
          'Artisan Properties (artisanproperties.com)')
    elevated = fixture_account('realestate-elevated.com')
    check('unverified with a site name: both names',
          idm.label_account_text(elevated, idm.site_identity(elevated, home(elevated.domain))),
          'Vision Real Estate & Property Management, which calls itself Emily Kelley on its '
          'website (realestate-elevated.com)')
    check('unverified, no site name: the Attio name only',
          idm.label_account_text(irt, idm.site_identity(irt, None)),
          'Highland Ridge Apartments (irtliving.com)')
    check('no identity: the old text', idm.label_account_text(irt, None),
          'Highland Ridge Apartments (irtliving.com)')


# ------------------------------------------------------------ find integration


def _clients():
    clients = find_fixtures.build_fixture_clients(_FIX, CONFIG)
    fetched: list[str] = []
    exa_asked: list[dict] = []
    fetch, transport = clients['fetch'], clients['exa_transport']
    clients['fetch'] = lambda url: fetched.append(url) or fetch(url)
    clients['exa_transport'] = lambda u, h, b: exa_asked.append(b) or transport(u, h, b)
    return clients, fetched, exa_asked


def _stage(report: dict, name: str) -> dict:
    return next(s for s in report['stages'] if s['name'] == name)


def _rows(path: str) -> tuple[list[str], list[dict]]:
    with open(path, newline='') as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def test_find_batch() -> None:
    clients, fetched, exa_asked = _clients()
    with tempfile.TemporaryDirectory() as tmp:
        (code, report), _out, _err = _quiet(find_mod.find_batch, accounts_file=_ACCOUNTS_TXT,
                                            label='idfx', runs_directory=tmp, clients=clients)
        check('find over the identity fixture exits 0', code, 0)
        check('balanced', report.get('balanced'), True)
        for stage in report['stages']:
            check(f"{stage['name']} balances", stage['arrived'],
                  stage['passed'] + len(stage['stopped']))

        ident = _stage(report, 'identity')
        check('identity: eight pass, the unconfirmed one is binned',
              (ident['arrived'], ident['passed'],
               [(s['id'], s['reason']) for s in ident['stopped']]),
              (9, 8, [('acct:realestate-elevated.com', 'identity:unverified')]))
        check('identity flags', sorted((f['id'], f['reason'], f['detail']) for f in ident['flags']), sorted([
            ('acct:irtliving.com', 'identity:name_fix', 'Highland Ridge Apartments -> IRT Living'),
            ('acct:robbinspropertyllc.com', 'identity:name_fix',
             'The Parq at Cross Creek -> Robbins Property Associates, LLC'),
            ('acct:chicagoapartmentfinders.com', 'identity:name_fix',
             'Coldwell Banker Realty Rental Division-Hyde Park -> Chicago Apartment Finders'),
            ('acct:archwaycommunities.org', 'identity:name_fix',
             'Mosaic Campus Apartments -> Archway Communities'),
            ('acct:chicagoapartmentfinders.com', 'identity:linkedin_from_homepage',
             'https://www.linkedin.com/company/chicago-apartment-finders')]))
        check('a binned account gets no pulls (beaufort is kept: its title writes the Attio name)',
              sorted(s['id'] for s in _stage(report, 'linkedin')['stopped'] + [
                  {'id': f['id']} for f in _stage(report, 'linkedin')['flags']]
                  if s['id'].startswith('pull:realestate-elevated.com')), [])
        _hdr, acct_rows = _rows(report['report']['accounts_csv'])
        binned_row = [r for r in acct_rows if r['company_domain'] == 'realestate-elevated.com']
        check('the binned account is in the accounts CSV, people_found blank, for the stamp',
              [(r['name_action'], r['people_found']) for r in binned_row], [('unverified', '')])
        check('the report lists it under identity.binned',
              [b['domain'] for b in report['report']['identity']['binned']], ['realestate-elevated.com'])
        check('each homepage fetched exactly once (the website reader reuses it)',
              sorted(u for u in fetched if u.endswith('/') and u.count('/') == 3),
              sorted(f'https://{d}/' for d in RECORDS))

        li = _stage(report, 'linkedin')
        stops = {s['id']: s['reason'] for s in li['stopped']}
        flags = {(f['id'], f['reason']): f['detail'] for f in li['flags']}
        check('artisan: four empty pulls on the wrong page',
              [stops.get(f'pull:artisanproperties.com:{k}') for k in 'ELOX'],
              ['linkedin:empty'] * 4)
        check('artisan: repaired, old -> new',
              flags.get(('pull:artisanproperties.com:E', 'linkedin:repaired')),
              'https://www.linkedin.com/company/atesian-properties -> '
              'https://www.linkedin.com/company/artisan-properties')
        check('artisan: the second set is ledgered :r; E and L found people',
              [stops.get(f'pull:artisanproperties.com:{k}:r', 'passed') for k in 'ELOX'],
              ['passed', 'passed', 'linkedin:empty', 'linkedin:empty'])
        check('ccl: four empty, repair finds the same page',
              ([stops.get(f'pull:cclmanagement.com:{k}') for k in 'ELOX'],
               flags.get(('pull:cclmanagement.com:E', 'linkedin:repair_none'))),
              (['linkedin:empty'] * 4, 'repair: exa names the page already tried '
                                       '(https://www.linkedin.com/company/cci-management)'))
        check('ccl: no second set', any(i.startswith('pull:cclmanagement.com') and i.endswith(':r')
                                        for i in stops), False)
        check('oneshot: repaired from the homepage, the :r set empty, never a second repair',
              (flags.get(('pull:oneshot-pm.com:E', 'linkedin:repaired')),
               [stops.get(f'pull:oneshot-pm.com:{k}:r') for k in 'ELOX'],
               sum(1 for (i, r) in flags if i.startswith('pull:oneshot-pm.com')
                   and r.startswith('linkedin:repair'))),
              ('https://www.linkedin.com/company/oneshot-old -> '
               'https://www.linkedin.com/company/oneshot-pm', ['linkedin:empty'] * 4, 1))
        check('no account repaired twice', sorted(i for i in stops if i.count(':') > 3), [])
        # realestate-elevated.com is binned at identity: no pulls, no repair.
        no_page = ('robbinspropertyllc.com', 'archwaycommunities.org', 'beaufort.rent')
        check('no page anywhere: repair_none after one Exa search',
              [flags.get((f'pull:{d}:E', 'linkedin:repair_none')) for d in no_page],
              ['repair: exa has no company page on the domain'] * 3)
        check('irt: its pulls found someone, no repair',
              [k for k in flags if k[0].startswith('pull:irtliving.com')], [])

        company = sorted(b['query'] for b in exa_asked if b.get('category') == 'company')
        check('one Exa company search per repaired-on-empty account, none for oneshot or irt',
              company, sorted(['artisanproperties.com', 'cclmanagement.com',
                               'chicagoapartmentfinders.com', *no_page]))
        site_queries = {b['includeDomains'][0]: b['query'] for b in exa_asked
                        if b.get('includeDomains')}
        check('team-page Exa query: the site name when the name is being fixed, else Attio',
              (site_queries.get('irtliving.com'), site_queries.get('archwaycommunities.org'),
               site_queries.get('artisanproperties.com'), site_queries.get('beaufort.rent')),
              ('IRT Living leadership team', 'Archway Communities leadership team',
               'Artisan Properties leadership team',
               'Middleton Street Property Management LLC leadership team'))
        check('repair spend: two reported + four estimates (the binned account never reaches '
              'repair), charged as exa_company',
              report['report']['budget']['by_kind'].get('exa_company'),
              round(6 * CONFIG['unit_cost_usd']['exa_company'], 4))

        calls: dict[str, int] = {}
        for _actor, payload in clients['apify'].calls:
            calls[payload['companies'][0]] = calls.get(payload['companies'][0], 0) + 1
        check('four pulls per page tried', calls, {
            'https://www.linkedin.com/company/independence-realty-trust': 4,
            'https://www.linkedin.com/company/chicago-apartment-finders': 4,
            'https://www.linkedin.com/company/atesian-properties': 4,
            'https://www.linkedin.com/company/artisan-properties': 4,
            'https://www.linkedin.com/company/cci-management/': 4,
            'https://www.linkedin.com/company/oneshot-old': 4,
            'https://www.linkedin.com/company/oneshot-pm': 4})

        sent = [u for t, u in clients['model'].calls if t == 'label_personas']
        rows = [json.loads(line) for u in sent for line in u.splitlines()[1:]]
        scott = next(r for r in rows if r['title'] == 'Chief Executive Officer')
        check('the label model reads both names for IRT', scott['account'],
              'Highland Ridge Apartments, which calls itself IRT Living on its website '
              '(irtliving.com)')
        label_flags = {(f['id'], f['reason']) for f in _stage(report, 'label')['flags']}
        check('IRT CEO: company mismatch sent to the model, kept',
              ('li:irtliving.com:ACwAAID0001', 'label:company_mismatch') in label_flags, True)

        extra = report['report']
        _, people = _rows(extra['people_csv'])
        check('people: the IRT CEO and the two Artisan people the repair found',
              sorted((p['full_name'], p['company_domain'], p['persona']) for p in people),
              [('Ada Artisan', 'artisanproperties.com', 'C-suite'),
               ('Lou Lease', 'artisanproperties.com', 'Leasing agent'),
               ('Scott Schaeffer', 'irtliving.com', 'C-suite')])

        header, accts = _rows(extra['accounts_csv'])
        check('accounts CSV header (C9)', header,
              ['record_id', 'company_domain', 'people_found', 'attio_name', 'site_name',
               'name_action', 'attio_linkedin', 'linkedin', 'linkedin_action'])
        by = {r['company_domain']: r for r in accts}
        check('artisan row: the repaired page, write',
              (by['artisanproperties.com']['people_found'], by['artisanproperties.com']['linkedin'],
               by['artisanproperties.com']['linkedin_action'],
               by['artisanproperties.com']['attio_linkedin']),
              ('2', 'https://www.linkedin.com/company/artisan-properties', 'write',
               'https://www.linkedin.com/company/atesian-properties'))
        check('ccl row: nothing to write',
              (by['cclmanagement.com']['linkedin'], by['cclmanagement.com']['linkedin_action']),
              ('https://www.linkedin.com/company/cci-management/', 'keep'))
        check('irt row: the name fix',
              (by['irtliving.com']['attio_name'], by['irtliving.com']['site_name'],
               by['irtliving.com']['name_action']),
              ('Highland Ridge Apartments', 'IRT Living', 'write'))
        check('chicago row: the homepage page, write',
              (by['chicagoapartmentfinders.com']['linkedin'],
               by['chicagoapartmentfinders.com']['linkedin_action']),
              ('https://www.linkedin.com/company/chicago-apartment-finders', 'write'))
        check('beaufort row: kept, the site name that carries it shown, nothing to write',
              (by['beaufort.rent']['site_name'], by['beaufort.rent']['name_action'],
               by['beaufort.rent']['linkedin_action']),
              ('Middleton Street Property Management', 'keep', 'none'))
        summary = extra['identity']
        check('report: name actions', summary['name_actions'],
              {'write': 4, 'unverified': 1, 'keep': 4})
        check('report: LinkedIn changes', [(c['domain'], c['source'])
                                           for c in summary['linkedin_changes']],
              [('chicagoapartmentfinders.com', 'homepage'), ('artisanproperties.com', 'exa'),
               ('oneshot-pm.com', 'homepage')])
        check('report: per-account identity',
              next(a for a in extra['accounts'] if a['domain'] == 'artisanproperties.com')
              ['identity']['linkedin_source'], 'exa')
        check('cost: repair Exa counted in exa_usd', report['cost']['exa_usd'] >=
              round(7 * CONFIG['unit_cost_usd']['exa_company'], 4), True)


def test_no_budget_no_repair_search() -> None:
    """The four empty pulls cost $0.05 each against a $0.20 cap: the repair
    search ($0.007) no longer fits, so it is never sent; with no Exa key the
    same."""
    empty = {'status': 'SUCCEEDED', 'usd': 0.05, 'items': []}
    runs = {'https://www.linkedin.com/company/atesian-properties': {k: empty for k in 'ELOX'}}
    for label, overrides, cap in (('nobudget', {}, 0.20), ('nokey', {'exa_key': None}, None)):
        clients, _fetched, exa_asked = _clients()
        clients['apify'] = find_fixtures.FixturePersonaApify(runs, CONFIG)
        clients.update(overrides)
        with tempfile.TemporaryDirectory() as tmp:
            (code, report), _out, _err = _quiet(
                find_mod.find_batch, account_domain='artisanproperties.com', label=label,
                runs_directory=tmp, clients=clients, cap_usd=cap)
            check(f'{label}: exits 0', code, 0)
            flags = {(f['id'], f['reason']): f['detail']
                     for f in _stage(report, 'linkedin')['flags']}
            check(f'{label}: four pulls ran, the repair search was never sent',
                  (len(clients['apify'].calls),
                   flags.get(('pull:artisanproperties.com:E', 'linkedin:repair_none')),
                   [b for b in exa_asked if b.get('category') == 'company']),
                  (4, 'repair: no Exa key or budget', []))


# ------------------------------------------------------------ the identity command


def test_identity_command() -> None:
    clients = find_fixtures.build_fixture_clients(_FIX, CONFIG)
    exa_asked: list[dict] = []
    transport = clients['exa_transport']
    clients['exa_transport'] = lambda u, h, b: exa_asked.append(b) or transport(u, h, b)
    with tempfile.TemporaryDirectory() as tmp:
        (code, report), out, _err = _quiet(find_mod.identity_batch, accounts_file=_ACCOUNTS_TXT,
                                           label='idcmd', runs_directory=tmp, clients=clients)
        check('identity command exits 0', code, 0)
        check('only the account and identity stages',
              [s['name'] for s in report['stages']], ['account', 'identity'])
        check('free: no pull, no Exa, no model',
              (clients['apify'].calls, exa_asked, clients['model'].calls), ([], [], []))
        path = report['report']['identity_csv']
        check('CSV path', os.path.basename(path), f"{report['started'][:10]}-idcmd-identity.csv")
        header, rows = _rows(path)
        check('identity CSV header (C9)', tuple(header), find_mod.IDENTITY_CSV_COLUMNS)
        check('one row per account', [r['company_domain'] for r in rows], list(RECORDS))
        by = {r['company_domain']: r for r in rows}
        check('irt row', {k: by['irtliving.com'][k] for k in
                          ('record_id', 'attio_name', 'site_name', 'name_source', 'name_action',
                           'linkedin_source', 'linkedin_action')},
              {'record_id': RECORDS['irtliving.com']['id']['record_id'],
               'attio_name': 'Highland Ridge Apartments', 'site_name': 'IRT Living',
               'name_source': 'og_site_name', 'name_action': 'write', 'linkedin_source': 'attio',
               'linkedin_action': 'keep'})
        check('artisan: no repair in the free command',
              (by['artisanproperties.com']['linkedin'], by['artisanproperties.com']['linkedin_action']),
              ('https://www.linkedin.com/company/atesian-properties', 'keep'))
        check('detail column carries the reason',
              by['beaufort.rent']['detail'],
              "attio name shares no word with 'beaufort'; the site's title carries it")
        check('prints every proposed name change', [line for line in out.splitlines()
                                                    if line.startswith('[identity] name ')], [
            "[identity] name  irtliving.com: 'Highland Ridge Apartments' -> 'IRT Living' "
            "(og_site_name)",
            "[identity] name  robbinspropertyllc.com: 'The Parq at Cross Creek' -> "
            "'Robbins Property Associates, LLC' (json_ld)",
            "[identity] name  chicagoapartmentfinders.com: 'Coldwell Banker Realty Rental "
            "Division-Hyde Park' -> 'Chicago Apartment Finders' (og_site_name)",
            "[identity] name  archwaycommunities.org: 'Mosaic Campus Apartments' -> "
            "'Archway Communities' (title)"])
        check('report written', os.path.exists(os.path.join(tmp, f"{report['run_id']}.json")), True)

        (code, report2), _out, err = _quiet(find_mod.identity_batch, accounts_file=_ACCOUNTS_TXT,
                                            label='idcmd', runs_directory=tmp, clients=clients)
        check('label collision exits 2', (code, report2, 'new --label' in err), (2, {}, True))

        code, _out, _err = _quiet(cli.main, ['identity', '--accounts-file', _ACCOUNTS_TXT,
                                                  '--label', 'idcli', '--fixtures', _FIX,
                                                  '--runs-dir', tmp])
        check('CLI: python3 -m tools.finder identity --fixtures', code, 0)
        check('CLI wrote its CSV', any(f.endswith('-idcli-identity.csv') for f in os.listdir(tmp)),
              True)


TESTS = (
    test_real_name_cases, test_verification, test_candidates, test_review_cases, test_linkedin_rules,
    test_repair_unit, test_label_account_text, test_find_batch, test_no_budget_no_repair_search,
    test_identity_command,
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
    print(f"all {len(TESTS)} identity tests passed")
    return 0


if __name__ == '__main__':
    sys.exit(main())
