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
import copy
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
from . import icp as icp_mod  # noqa: E402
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

# 2026-10-23 Exa cost trim (context/process/19-exa-cost-trim.md): the tests
# written before it pin the repair's old behaviour (every `exa_repair` switch
# off); test_exa_repair_* turn each one on.
LEGACY_REPAIR = {'own_domain_only': False, 'skip_without_homepage_link': False,
                 'skip_when_site_found_people': False}
_real_find_load = find_mod.load_config


def _legacy_repair_load(*args, **kwargs):
    cfg = _real_find_load(*args, **kwargs)
    cfg['exa_repair'] = dict(LEGACY_REPAIR)
    return cfg


find_mod.load_config = _legacy_repair_load
CONFIG['exa_repair'] = dict(LEGACY_REPAIR)
# The pull rows `find` writes per account (`persona_pulls.active`: since
# 2026-10-14 the one merged search, M).
KEYS = find_mod.pulls_mod.active_keys(CONFIG)
K0 = KEYS[0]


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
    # The fixture page names only the agent. The live site also writes
    # "Vision Real Estate & Property Management" in its body, which since
    # bug 16 confirms it (test_name_in_homepage_text); this fixture keeps the
    # person-only page so the batch below still has one binned account.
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
        # '3l' is too short for a shared word, but the label is spelled
        # from the name: 3l + living (binned 2026-10-05, fixed 2026-10-08).
        ('3L Living', '3lliving.com', True),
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

    # A homepage that was not read is no evidence against the firm
    # (2026-10-08): with nothing else to confirm it the account is retried
    # later, never binned.
    for page_, why in ((None, 'not fetched'), (Page(status=0, url='https://x/', text=''), '0'),
                       (Page(status=403, url='https://x/', text='<title>IRT Living</title>'), '403'),
                       (Page(status=200, url='https://x/', text=''), 'empty'),
                       (Page(status=200, url='https://x/',
                             text='<title>Checking your browser - reCAPTCHA</title>'),
                        'challenge page')):
        got = idm.site_identity(account('irtliving.com', 'Highland Ridge Apartments'), page_)
        check(f'homepage {why}: retry, not binned, says why',
              (got.name_action, got.site_name, got.confirmed_by, got.detail),
              ('retry', None, '',
               f"homepage not read ({why}); attio name shares no word with 'irtliving'; "
               "searched again later, not binned"))
        got = idm.site_identity(account('irtliving.com', 'IRT Living'), page_)
        check(f'homepage {why}: a verified Attio name is kept', got.name_action, 'keep')
        got = idm.site_identity(account('irtliving.com', 'Highland Ridge Apartments',
                                        'https://www.linkedin.com/company/irt-living'), page_)
        check(f'homepage {why}: a company page that spells the domain keeps it',
              (got.name_action, got.confirmed_by, got.detail),
              ('keep', 'linkedin', "attio name shares no word with 'irtliving'; the company page "
                                   f"irt-living does (homepage not read: {why})"))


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


def test_exa_repair_switches() -> None:
    """2026-10-23: own_domain_only asks for the firm's own site, 1 result;
    skip_without_homepage_link sends no search when the homepage was read
    and links no company page; an unread homepage still searches."""
    on = copy.deepcopy(CONFIG)
    on['exa_repair'] = {'own_domain_only': True, 'skip_without_homepage_link': False,
                        'skip_when_site_found_people': False}
    exa = FakeExa()
    artisan = fixture_account('artisanproperties.com')
    before = idm.site_identity(artisan, home('artisanproperties.com'))
    after, usd = idm.repair_linkedin(artisan, before, home('artisanproperties.com'), transport=exa,
                                     api_key='k', config=on)
    check('own_domain_only: own site, 1 result, no category', exa.calls[0][2],
          {'query': 'artisanproperties.com', 'includeDomains': ['artisanproperties.com'], 'numResults': 1,
           'contents': {'text': {'maxCharacters': 1500}}})
    check('own_domain_only: still finds the page', (after.linkedin, after.linkedin_source),
          ('https://www.linkedin.com/company/artisan-properties', 'exa'))

    on['exa_repair']['skip_without_homepage_link'] = True
    exa = FakeExa()
    after, usd = idm.repair_linkedin(artisan, before, home('artisanproperties.com'), transport=exa,
                                     api_key='k', config=on)
    check('skip_without_homepage_link: read homepage, no link -> no search, nothing spent',
          (len(exa.calls), usd, after.detail.endswith('repair: homepage read, no company link (Exa skipped)')),
          (0, 0.0, True))
    oneshot = fixture_account('oneshot-pm.com')
    after, usd = idm.repair_linkedin(oneshot, idm.site_identity(oneshot, home('oneshot-pm.com')),
                                     home('oneshot-pm.com'), transport=exa, api_key='k', config=on)
    check('skip_without_homepage_link: a homepage link still repairs, free',
          (after.linkedin_source, usd, len(exa.calls)), ('homepage', 0.0, 0))
    after, usd = idm.repair_linkedin(artisan, idm.site_identity(artisan, None), None,
                                     transport=exa, api_key='k', config=on)
    check('skip_without_homepage_link: an unread homepage still searches Exa', len(exa.calls), 1)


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
    # irt's Attio page is independence-realty-trust, whose initials spell
    # 'irt': with the homepage unread, the page alone confirms the account,
    # and the label model reads the page.
    check('confirmed by its company page alone: the page rides along',
          idm.label_account_text(irt, idm.site_identity(irt, None)),
          'Highland Ridge Apartments (irtliving.com, LinkedIn page independence-realty-trust)')
    no_page = account('irtliving.com', 'Highland Ridge Apartments')
    check('retry, no site name: the Attio name only',
          idm.label_account_text(no_page, idm.site_identity(no_page, None)),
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
        check('artisan: the pulls answer empty on the wrong page',
              [stops.get(f'pull:artisanproperties.com:{k}') for k in KEYS],
              ['linkedin:empty'] * len(KEYS))
        check('artisan: repaired, old -> new',
              flags.get((f'pull:artisanproperties.com:{K0}', 'linkedin:repaired')),
              'https://www.linkedin.com/company/atesian-properties -> '
              'https://www.linkedin.com/company/artisan-properties')
        check('artisan: the second set is ledgered :r; M found the CEO and the agent',
              [stops.get(f'pull:artisanproperties.com:{k}:r', 'passed') for k in KEYS],
              ['passed'])
        check('ccl: empty, repair finds the same page',
              ([stops.get(f'pull:cclmanagement.com:{k}') for k in KEYS],
               flags.get((f'pull:cclmanagement.com:{K0}', 'linkedin:repair_none'))),
              (['linkedin:empty'] * len(KEYS), 'repair: exa names the page already tried '
                                               '(https://www.linkedin.com/company/cci-management)'))
        check('ccl: no second set', any(i.startswith('pull:cclmanagement.com') and i.endswith(':r')
                                        for i in stops), False)
        check('oneshot: repaired from the homepage, the :r set empty, never a second repair',
              (flags.get((f'pull:oneshot-pm.com:{K0}', 'linkedin:repaired')),
               [stops.get(f'pull:oneshot-pm.com:{k}:r') for k in KEYS],
               sum(1 for (i, r) in flags if i.startswith('pull:oneshot-pm.com')
                   and r.startswith('linkedin:repair'))),
              ('https://www.linkedin.com/company/oneshot-old -> '
               'https://www.linkedin.com/company/oneshot-pm', ['linkedin:empty'] * len(KEYS), 1))
        check('no account repaired twice', sorted(i for i in stops if i.count(':') > 3), [])
        # realestate-elevated.com is binned at identity: no pulls, no repair.
        no_page = ('robbinspropertyllc.com', 'archwaycommunities.org', 'beaufort.rent')
        check('no page anywhere: repair_none after one Exa search',
              [flags.get((f'pull:{d}:{K0}', 'linkedin:repair_none')) for d in no_page],
              ['repair: exa has no company page on the domain'] * 3)
        # bug 21 (2026-10-09): irt's one LinkedIn row is at another company
        # page (irt-living), so its pulls count as empty and it gets the one
        # repair; its homepage names the page already tried and Exa none.
        check('irt: its only row is at another company page, one repair finds nothing new',
              [k for k in flags if k[0].startswith('pull:irtliving.com')],
              [(f'pull:irtliving.com:{K0}', 'linkedin:repair_none')])

        company = sorted(b['query'] for b in exa_asked if b.get('category') == 'company')
        check('one Exa company search per repaired-on-empty account, none for oneshot',
              company, sorted(['artisanproperties.com', 'cclmanagement.com',
                               'chicagoapartmentfinders.com', 'irtliving.com', *no_page]))
        site_queries = {b['includeDomains'][0]: b['query'] for b in exa_asked
                        if b.get('includeDomains')}
        check('team-page Exa query: the site name when the name is being fixed, else Attio',
              (site_queries.get('irtliving.com'), site_queries.get('archwaycommunities.org'),
               site_queries.get('artisanproperties.com'), site_queries.get('beaufort.rent')),
              ('IRT Living leadership team', 'Archway Communities leadership team',
               'Artisan Properties leadership team',
               'Middleton Street Property Management LLC leadership team'))
        check('repair spend: two reported + five estimates (the binned account never reaches '
              'repair), charged as exa_company',
              report['report']['budget']['by_kind'].get('exa_company'),
              round(7 * CONFIG['unit_cost_usd']['exa_company'], 4))

        calls: dict[str, int] = {}
        for _actor, payload in clients['apify'].calls:
            calls[payload['companies'][0]] = calls.get(payload['companies'][0], 0) + 1
        check('one run (M) per page tried', calls, {
            'https://www.linkedin.com/company/independence-realty-trust': len(KEYS),
            'https://www.linkedin.com/company/chicago-apartment-finders': len(KEYS),
            'https://www.linkedin.com/company/atesian-properties': len(KEYS),
            'https://www.linkedin.com/company/artisan-properties': len(KEYS),
            'https://www.linkedin.com/company/cci-management/': len(KEYS),
            'https://www.linkedin.com/company/oneshot-old': len(KEYS),
            'https://www.linkedin.com/company/oneshot-pm': len(KEYS)})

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
    """The empty pull costs the whole $0.20 cap: the repair search ($0.007)
    no longer fits, so it is never sent; with no Exa key the same."""
    empty = {'status': 'SUCCEEDED', 'usd': 0.20, 'items': []}
    runs = {'https://www.linkedin.com/company/atesian-properties': {k: empty for k in KEYS}}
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
            check(f'{label}: the pull ran (M), the repair search was never sent',
                  (len(clients['apify'].calls),
                   flags.get((f'pull:artisanproperties.com:{K0}', 'linkedin:repair_none')),
                   [b for b in exa_asked if b.get('category') == 'company']),
                  (len(KEYS), 'repair: no Exa key or budget', []))


# ------------------------------------------------------------ the identity command


def test_identity_command() -> None:
    clients = find_fixtures.build_fixture_clients(_FIX, CONFIG)
    exa_asked: list[dict] = []
    transport = clients['exa_transport']
    clients['exa_transport'] = lambda u, h, b: exa_asked.append(b) or transport(u, h, b)
    with tempfile.TemporaryDirectory() as tmp:
        (code, report), out, _err = _quiet(find_mod.identity_batch, accounts_file=_ACCOUNTS_TXT,
                                           label='idcmd', runs_directory=tmp, clients=clients,
                                           icp=False)
        check('identity command exits 0', code, 0)
        check('--no-icp: only the account and identity stages',
              [s['name'] for s in report['stages']], ['account', 'identity'])
        check('--no-icp is free: no pull, no Exa, no model',
              (clients['apify'].calls, exa_asked, clients['model'].calls, report['cost']['total_usd']),
              ([], [], [], 0.0))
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
        check('confirmed_by column; no ICP columns filled without the pre-check',
              (by['beaufort.rent']['confirmed_by'], by['irtliving.com']['confirmed_by'],
               by['realestate-elevated.com']['confirmed_by'],
               {r['icp_verdict'] for r in rows}, by['cclmanagement.com']['attio_icp_status']),
              ('site', 'site_name', '', {''}, 'In ICP'))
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


# ------------------------------------------------ the 2026-10-08 identity fixes


BINNED = _load('binned_2026-10-08.json')

# The 36 accounts the identity station binned 2026-10-05..08 (Attio
# icp_status Unreachable), with the homepage heads fetched 2026-10-08
# (`fixtures/identity/binned_2026-10-08.json`). domain -> (action,
# confirmed_by, site name). Four stay binned on these heads: nothing on the
# homepage head, the domain or the company page ties the Attio record to the
# domain. The live bodies of all four name the firm, which confirms them
# since bug 16 (2026-10-09, test_name_in_homepage_text).
BINNED_WANT = {
    'jewishhomelife.org': ('keep', 'linkedin', None),          # 403; jewish-homelife
    '3lliving.com': ('write', 'site_name', '3L Living'),       # 3l + living
    'aglivingapts.com': ('keep', 'attio_name', None),          # ag + living + apts
    'realestate-elevated.com': ('unverified', '', 'Emily Kelley'),
    'robbinspropertyllc.com': ('keep', 'linkedin', None),      # 403; robbins-p-a
    '303rent.com': ('write', 'site_name+linkedin', 'RPM Colorado'),
    'reeapartments.com': ('keep', 'linkedin', None),           # 502; r-e-e + apartments
    'birchstonecapital.com': ('write', 'site_name+linkedin', 'Ashcroft Capital'),
    'glenuna.com': ('keep', 'linkedin', None),                 # glen-una-management
    's-h-m.com': ('keep', 'site', 'SOUTHHAMPTON MANAGEMENT, INC.'),   # one letter apart
    'cjproperties.org': ('keep', 'attio_name', 'CJ Real Estate, Inc.'),
    'flrentsource.com': ('keep', 'site', 'Palms Island Property Management'),
    'harrisonpearson.com': ('write', 'site_name+linkedin', 'HP Real Estate'),
    'jhmproperties.com': ('keep', 'attio_name', 'Prodigy Real Estate Group Inc.'),  # J H M
    'availablerentals.bfpminc.com': ('write', 'site_name+linkedin',
                                     'Beach Front Property Management'),
    'wrcompanies.com': ('keep', 'attio_name', 'WindRiver Companies'),   # Wind River
    'landlordaustin.com': ('unverified', '', None),
    'nmresidential.com': ('keep', 'attio_name', 'NM Residential'),
    'mmproperties.com': ('keep', 'attio_name', 'M&M Property Services & Management'),
    'inv-rel.com': ('unverified', '', 'Real Estate and Apartment Complexes'),
    'mmpropmgt.com': ('write', 'site_name', 'M & M Property Management Inc.'),
    'thectgroupllc.com': ('write', 'site_name', 'The CT Group'),   # the + ct + group + llc
    'athomehere.com': ('write', 'site_name+linkedin', 'At Home Real Estate Services'),
    'somliving.com': ('write', 'site_name', 'South Oxford Management'),
    'acorn-oak.com': ('write', 'site_name', 'Acorn & Oak'),
    'cottonwoodpropertiesnc.com': ('keep', 'linkedin', None),  # challenge page
    'detpro.com': ('write', 'site_name+linkedin', 'Metro Detroit Property Management'),
    'fandfinc.com': ('write', 'site_name', 'F&F Properties'),
    'heritageproperties.com': ('write', 'site_name', 'Heritage Properties'),
    'onqpm.com': ('write', 'site_name', 'On Q Property Management'),
    'rh-45.com': ('write', 'site_name+linkedin', 'Rhodium Management'),
    'rpmcolo.com': ('write', 'site_name+linkedin', 'RPM Colorado'),
    '899-rent.com': ('unverified', '', 'Rent'),
    'fyve.com': ('write', 'site_name+linkedin', 'Intempus Realty, Inc.'),
    'mnpre.com': ('write', 'site_name+linkedin', 'Mountain-n-Plains'),
    'ptmproperties.com': ('write', 'site_name+linkedin', 'Personal Touch Property Management'),
}


def test_binned_batch_cases() -> None:
    """Silent-failure audit finding #3: real firms the 10-07/08 batches
    binned. Each homepage head is the live one; the expected verdicts are
    checked by hand against the site and its company page."""
    check('every binned account has an expectation', sorted(BINNED), sorted(BINNED_WANT))
    for domain, entry in BINNED.items():
        acct = account(domain, entry['attio_name'], entry['linkedin'])
        page = Page(status=entry['status'], url=entry['final_url'], text=entry['html'])
        got = idm.site_identity(acct, page)
        check(f'binned {domain}', (got.name_action, got.confirmed_by, got.site_name),
              BINNED_WANT.get(domain))
    unbinned = sum(1 for want in BINNED_WANT.values() if want[0] != 'unverified')
    check('32 of the 36 binned accounts are confirmed by the fixed rules', unbinned, 32)


def test_spelled_rules() -> None:
    """The spelled-out check (`_spelled` via `name_verified`): a domain
    spelled entirely from a name's words and initials, never from industry
    words alone."""
    yes = (('Wind River Management', 'wrcompanies.com'),        # w r + companies
           ('WindRiver Companies', 'wrcompanies.com'),          # camelCase split
           ('On Q Property Management', 'onqpm.com'),           # on q + p m
           ('NM Residential', 'nmresidential.com'),
           ('CJ Real Estate', 'cjproperties.org'),
           ('M&M Properties', 'mmproperties.com'),
           ('F&F Properties', 'fandfinc.com'),                  # f and f + inc
           ('South Oxford Management', 'somliving.com'),        # s o m + living
           ('Jerome H Meyer & Co', 'jhmproperties.com'),        # j h m + properties
           ('Cottonwood Properties', 'cottonwoodpropertiesnc.com'),   # a state at the end
           ('Real Estate Equities', 'reeapartments.com'))       # r e e: a run with a firm word
    no = (('Smith Property Management', 'pmhomes.com'),         # 'pm' is industry words only
          ('Property Management', 'propertymanagementpros.com'),
          ('Highland Ridge Apartments', 'irtliving.com'),
          ('Louisiana Coastal Management', '899-rent.com'),
          ('Investment Realty, Inc. - Ft. Leonard Wood', 'inv-rel.com'),   # prefixes are not words
          ('The Willows Apartments', 'snowdenproperties.com'),
          ('Ab', 'abrentals.com'))                              # one 2-letter word + a filler...
    for name, domain in yes:
        check(f'spelled: {name} / {domain}', idm.name_verified(name, domain), True)
    for name, domain in no[:-1]:
        check(f'not spelled: {name} / {domain}', idm.name_verified(name, domain), False)
    check('two name letters are the floor: "Ab" spells abrentals', idm.name_verified(*no[-1]), True)
    check('one name letter is not', idm.name_verified('A Rentals', 'arentals.com'), False)


def test_page_rules() -> None:
    """The company LinkedIn page as a second source (2026-10-08)."""
    li = 'https://www.linkedin.com/company/'
    check('slug words', idm.page_words(li + 'm&m-property-management-inc.'),
          ['m', 'm', 'property', 'management', 'inc'])
    check('a numeric page names nobody', idm.page_words(li + '10237494'), [])
    check('not a company page', idm.page_words('https://www.linkedin.com/in/someone'), [])
    for slug, domain, want in (('heritage-properties-inc', 'heritageproperties.com', True),
                               ('glen-una-management', 'glenuna.com', True),
                               ('real-estate-equities', 'reeapartments.com', True),
                               ('the-ct-group', 'thectgroupllc.com', True),
                               ('reliable-property-management-inc.', 'landlordaustin.com', False),
                               ('property-management', 'propertymanagementpros.com', False),
                               ('10237494', 'heritageproperties.com', False)):
        check(f'page spells the domain: {slug} / {domain}', idm.page_verified(li + slug, domain),
              want)
    for name, slug, want in (
            ('Rhodium Management', 'rhodium-residence-management', True),
            ('RPM Colorado', 'real-property-management-colorado', True),
            ('HP Real Estate', 'harrison-pearson-associates-inc.', True),
            ('F&F Properties', 'fandfproperties', True),
            ('Ashcroft Capital', 'ashcroft-capital-llc', True),
            ('Intempus Realty, Inc.', 'intempus-realty', True),
            # A title carrying the firm among other words never spells it.
            ('Top Rated Property Management Company Intempus Realty', 'intempus-realty', False),
            ('Sueba USA Corporation', 'southhampton-management', False),
            ('Checking your browser', 'cottonwood-properties', False),
            ('Rent', 'louisiana-coastal-management', False),
            ('Property Management', 'property-management-pros', False),
            ('Emily Kelley', 'agent-elite', False)):
        check(f'name spells the page: {name} / {slug}', idm.name_on_page(name, li + slug), want)

    # A page that spells the domain confirms the account but writes nothing;
    # a junk homepage title next to it is never written.
    got = idm.site_identity(account('glenuna.com', 'Calumet Business Center', li + 'glen-una-management'),
                            html_page('<title>Rent</title>'))
    check('page only: keep, nothing written, the junk title shown',
          (got.name_action, got.confirmed_by, got.site_name), ('keep', 'linkedin', 'Rent'))
    # The homepage's own single link counts when Attio has none.
    got = idm.site_identity(account('detpro.com', 'detpro.com'),
                            html_page('<title>Metro Detroit Property Management</title>'
                                      f'<a href="{li}metro-detroit-property-management">in</a>'))
    check("no Attio page: the homepage's one link is the page the name spells",
          (got.name_action, got.confirmed_by, got.site_name, got.linkedin_action),
          ('write', 'site_name+linkedin', 'Metro Detroit Property Management', 'write'))


def test_candidates_2026_10_08() -> None:
    """Separators and trims added for the real titles of 2026-10-08."""
    d = 'x.com'
    for title, want in (
            ('Homepage -NM Residential', ['NM Residential']),
            ('Homes for Rent in North Carolina / Acorn &amp; Oak', ['Acorn & Oak']),
            ('Top Rated Property Management Company I Intempus Realty, Inc.',
             ['Top Rated Property Management Company', 'Intempus Realty, Inc.']),
            ('Heritage Properties in MS, TX, LA, AL, TN, ND', ['Heritage Properties']),
            ('Palms Island Property Management Serving Tampa, FL',
             ['Palms Island Property Management']),
            ('At Home Real Estate Services Home | Missouri', ['At Home Real Estate Services']),
            ('Apartments for Rent near Tampa', []),
            ('Mountain-n-Plains', ['Mountain-n-Plains'])):
        check(f'candidates: {title}', [c[0] for c in idm.site_candidates(f'<title>{title}</title>', d)],
              want)
    check('a home page named Home keeps its name', [c[0] for c in idm.site_candidates(
        '<title>Sweet Home</title>', d)], ['Sweet Home'])
    for html, why in (('<title>Just a moment...</title>', 'challenge page'),
                      ('<script>window._cf_chl_opt={}</script>', 'challenge page'),
                      ('<title>Attention Required! | Cloudflare</title>', 'challenge page'),
                      ('<title>Acme Property Management</title>'
                       '<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>',
                       None)):
        check(f'challenge: {html[:40]}', idm.homepage_unread(html_page(html)), why)


def test_retry_in_find() -> None:
    """A homepage that could not be read and nothing else confirms: no pulls,
    not binned (not in the accounts CSV, so the stamp never writes
    Unreachable), not marked searched; the planner sends it back to find."""
    clients, _fetched, _exa = _clients()
    pages = {**PAGES, 'https://irtliving.com/': {'status': 403, 'url': 'https://irtliving.com/',
                                                 'html': ''}}
    clients['fetch'] = find_fixtures._fetcher(pages)
    records = [dict(RECORDS['irtliving.com'])]
    records[0] = json.loads(json.dumps(records[0]))
    records[0]['values']['linkedin'] = []
    clients['attio'] = find_fixtures.FixtureFindAttio(records)
    with tempfile.TemporaryDirectory() as tmp:
        (code, report), _out, _err = _quiet(find_mod.find_batch, account_domain='irtliving.com',
                                            label='retry', runs_directory=tmp, clients=clients)
        check('retry: exits 0, balanced', (code, report.get('balanced')), (0, True))
        ident = _stage(report, 'identity')
        check('retry: stops identity:homepage_unread, says why',
              [(s['id'], s['reason'], s['detail']) for s in ident['stopped']],
              [('acct:irtliving.com', 'identity:homepage_unread',
                "homepage not read (403); attio name shares no word with 'irtliving'; "
                "searched again later, not binned (try 1 of 3)")])
        check('retry: no pulls', clients['apify'].calls, [])
        _hdr, rows = _rows(report['report']['accounts_csv'])
        check('retry: not in the accounts CSV (never binned, never stamped searched)', rows, [])
        check('retry: listed in the report, not under binned',
              ([r['domain'] for r in report['report']['identity']['retry']],
               report['report']['identity']['binned']), (['irtliving.com'], []))


def _unread_clients():
    """irtliving.com with its homepage answering 403 and no Attio LinkedIn
    page: nothing confirms it, so the identity station says retry."""
    clients, _fetched, _exa = _clients()
    pages = {**PAGES, 'https://irtliving.com/': {'status': 403, 'url': 'https://irtliving.com/',
                                                 'html': ''}}
    clients['fetch'] = find_fixtures._fetcher(pages)
    record = json.loads(json.dumps(RECORDS['irtliving.com']))
    record['values']['linkedin'] = []
    clients['attio'] = find_fixtures.FixtureFindAttio([record])
    return clients


def _prior_report(directory: str, name: str, started: str, domains: list[str], *,
                  tool: str = 'finder', fixtures: str | None = None) -> None:
    """An earlier run report as `report_mod.write_report` lays it out, with
    only what `find.unread_history` reads."""
    body = {'identity': {'retry': [{'domain': d, 'detail': 'homepage not read (403)'}
                                   for d in domains]}}
    if fixtures:
        body['fixtures'] = fixtures
    with open(os.path.join(directory, name), 'w') as f:
        json.dump({'tool': tool, 'started': started, 'report': body}, f)


def test_unread_history() -> None:
    """The days a homepage was not read, from earlier finder reports: one
    per day however many runs, never a replay, never another tool's file."""
    with tempfile.TemporaryDirectory() as tmp:
        _prior_report(tmp, 'a.json', '2026-01-01T09:00:00Z', ['irtliving.com', 'x.com'])
        _prior_report(tmp, 'b.json', '2026-01-01T15:00:00Z', ['irtliving.com'])   # same day
        _prior_report(tmp, 'c.json', '2026-01-02T09:00:00Z', ['www.IRTliving.com'])
        _prior_report(tmp, 'd.json', '2026-01-03T09:00:00Z', ['irtliving.com'],
                      fixtures='tools/finder/fixtures/find')                     # a replay
        _prior_report(tmp, 'e.json', '2026-01-04T09:00:00Z', ['irtliving.com'], tool='ingest')
        with open(os.path.join(tmp, 'f.json'), 'w') as f:
            f.write('{"retry": not json')
        with open(os.path.join(tmp, 'g-people.csv'), 'w') as f:
            f.write('"retry"\n')
        check('history: days per domain, replays and other tools left out',
              find_mod.unread_history(tmp),
              {'irtliving.com': {'2026-01-01', '2026-01-02'}, 'x.com': {'2026-01-01'}})
        check('history: an empty or missing directory is no history',
              find_mod.unread_history(os.path.join(tmp, 'nope')), {})


def test_retry_cap_in_find() -> None:
    """Luka's default, at most 3 tries (2026-10-08): the second day a
    homepage is not read it is still retry; on the third it is binned like
    an unverified account (in the accounts CSV with people_found blank and
    name_action unverified, so the ingest stamp writes Unreachable), with
    its own reason. A replay's days and a second run on one day never
    count."""
    from ..ingest import bank as bank_mod
    with tempfile.TemporaryDirectory() as tmp:
        _prior_report(tmp, 'p1.json', '2026-01-01T09:00:00Z', ['irtliving.com'])
        _prior_report(tmp, 'p1b.json', '2026-01-01T17:00:00Z', ['irtliving.com'])
        _prior_report(tmp, 'px.json', '2026-01-02T09:00:00Z', ['irtliving.com'],
                      fixtures='tools/finder/fixtures/identity')
        clients = _unread_clients()
        (code, report), _out, _err = _quiet(find_mod.find_batch, account_domain='irtliving.com',
                                            label='cap2', runs_directory=tmp, clients=clients)
        ident = _stage(report, 'identity')
        check('cap: day 2 is still retry, try 2 of 3',
              (code, [(s['reason'], s['detail'][-12:]) for s in ident['stopped']]),
              (0, [('identity:homepage_unread', '(try 2 of 3)')]))
        check('cap: the report marks a real run as no replay', report['report']['fixtures'], None)

        _prior_report(tmp, 'p2.json', '2026-01-03T09:00:00Z', ['irtliving.com'])
        clients = _unread_clients()
        (code, report), _out, _err = _quiet(find_mod.find_batch, account_domain='irtliving.com',
                                            label='cap3', runs_directory=tmp, clients=clients)
        check('cap: exits 0, balanced', (code, report.get('balanced')), (0, True))
        ident = _stage(report, 'identity')
        today = report['started'][:10]
        check('cap: day 3 is binned with its own reason, the days named',
              [(s['id'], s['reason'], s['detail']) for s in ident['stopped']],
              [('acct:irtliving.com', 'identity:homepage_unread_cap',
                "homepage not read (403); attio name shares no word with 'irtliving'; "
                f"not read on 3 days (2026-01-01, 2026-01-03, {today}): binned")])
        check('cap: no pulls', clients['apify'].calls, [])
        _hdr, rows = _rows(report['report']['accounts_csv'])
        check('cap: in the accounts CSV as a binned row',
              [(r['company_domain'], r['people_found'], r['name_action']) for r in rows],
              [('irtliving.com', '', 'unverified')])
        block = report['report']['identity']
        check('cap: listed under binned, not under retry',
              ([b['domain'] for b in block['binned']], block['retry']), (['irtliving.com'], []))
        # The existing stamp path bins it, never over an Out verdict (e72f735).
        row = bank_mod.read_accounts_file(report['report']['accounts_csv'])[0]
        attio_name = RECORDS['irtliving.com']['values']['name'][0]['value']
        for status, binned in ((None, True), ('In ICP', True), ('Out - Commercial', False)):
            record = {'id': {'record_id': row.record_id},
                      'values': {'name': [{'value': attio_name}]}}
            if status:
                record['values']['icp_status'] = [{'option': {'title': status}}]
            values, _fixed, _stale = bank_mod.identity_values(row, record)
            check(f'cap: the stamp bins over {status or "blank"}: {binned}',
                  values.get('icp_status') == 'Unreachable', binned)


def test_retry_cap_in_identity_command() -> None:
    """The pre-check counts the same days and bins on the third: its CSV
    row is unverified, so `tools.ingest.run identity --apply` bins it."""
    with tempfile.TemporaryDirectory() as tmp:
        _prior_report(tmp, 'p1.json', '2026-01-01T09:00:00Z', ['irtliving.com'])
        _prior_report(tmp, 'p2.json', '2026-01-02T09:00:00Z', ['irtliving.com'])
        clients = _unread_clients()
        (code, report), _out, _err = _quiet(find_mod.identity_batch, account_domain='irtliving.com',
                                            label='capid', runs_directory=tmp, clients=clients,
                                            icp=False)
        check('cap (identity): exits 0', code, 0)
        check('cap (identity): stops identity:homepage_unread_cap',
              [s['reason'] for s in _stage(report, 'identity')['stopped']],
              ['identity:homepage_unread_cap'])
        _hdr, rows = _rows(report['report']['identity_csv'])
        check('cap (identity): the CSV row is unverified',
              [(r['company_domain'], r['name_action']) for r in rows],
              [('irtliving.com', 'unverified')])


# ------------------------------------------------------------ the ICP pre-check


def test_icp_unit() -> None:
    text = 'Acme Property Management\nWe manage homes and apartments for owners in Austin.'
    for reply, want in (
            ('{"verdict": "in_icp", "evidence": "We manage homes and apartments for owners"}',
             ('in_icp', 'We manage homes and apartments for owners')),
            ('```json\n{"verdict": "OUT_HOA", "evidence": "apartments for owners"}\n```',
             ('out_hoa', 'apartments for owners')),
            ('{"verdict": "out_hoa", "evidence": "community association management"}',
             ('unclear', 'community association management')),       # not on the page
            ('{"verdict": "out_commercial", "evidence": ""}', ('unclear', '')),
            ('{"verdict": "out_mobile_home", "evidence": "homes"}', ('unclear', 'homes')),
            ('{"verdict": "unclear", "evidence": ""}', ('unclear', '')),
            ('It is a property manager.', ('unclear', ''))):
        verdict, evidence, _detail = icp_mod.parse(reply, text)
        check(f'parse: {reply[:50]}', (verdict, evidence), want)
    page = html_page('<meta name="description" content="Residential property management in Austin">'
                     '<title>Acme PM</title><script>var x=1</script><p>Owners</p>')
    check('page text: the description, then the visible text (title first), no script',
          icp_mod.page_text(page), 'Residential property management in Austin\nAcme PM\nOwners')
    check('page text: cut at max_chars', len(icp_mod.page_text(page, max_chars=10)), 10)
    check('page text: an unread page has none',
          icp_mod.page_text(Page(status=403, url='x', text='<p>x</p>')), '')
    from .model import FixtureModel
    model = FixtureModel(icp={'acme.com': {'verdict': 'out_str', 'evidence': 'Owners'}},
                         usd_per_call=0.0002)
    got = icp_mod.check('Acme', 'acme.com', page, model=model)
    check('check: one call, the verdict, the cost', (got.verdict, got.evidence, got.usd,
                                                      len(model.calls)),
          ('out_str', 'Owners', 0.0002, 1))
    check('check: the prompt names the account the finder way',
          model.calls[0][1].splitlines()[:2], ['TASK: icp_verdict', 'ACCOUNT: Acme (acme.com)'])
    got = icp_mod.check('Acme', 'acme.com', Page(status=200, url='x', text=''), model=model)
    check('check: no text, no call', (got.verdict, got.detail, len(model.calls)),
          ('', 'no text on the homepage', 1))
    got = icp_mod.check('Acme', 'acme.com', page, model=FixtureModel(fail=True))
    check('check: a failed call is blank, never out', (got.verdict, got.detail[:11]),
          ('', 'model error'))


def test_icp_prompt_commercial_and_reo() -> None:
    # bug hunt 2026-10-19 P4: shopping-center / office-only / "commercial real
    # estate firm" pages are out_commercial (not unclear), bank/servicer REO
    # managers are out_not_pm, and a firm that also has residential rentals
    # stays in (Luka 2026-10-08: mixed commercial + residential is in).
    system = icp_mod.SYSTEM
    out_c = system[system.index('out_commercial:'):system.index('out_hoa:')]
    out_n = system[system.index('out_not_pm:'):system.index('unclear:')]
    in_icp = system[system.index('in_icp:'):system.index('out_commercial:')]
    check('icp prompt: shopping centers are commercial', 'shopping centers' in out_c, True)
    check('icp prompt: a commercial real estate firm is out_commercial, not unclear',
          'commercial real estate' in out_c and 'not unclear' in out_c, True)
    check('icp prompt: bank / servicer REO managers are out_not_pm',
          all(w in out_n for w in ('bank', 'servicer', 'REO')), True)
    check('icp prompt: mixed commercial + residential is still in_icp',
          'commercial work is in_icp' in in_icp, True)
    text = 'Schottenstein Property Group. Shopping centers across the Midwest.'
    check('icp parse: an out_commercial quote on the page stops',
          icp_mod.parse('{"verdict": "out_commercial", "evidence": "Shopping centers across the Midwest"}',
                        text)[0], 'out_commercial')


def test_identity_command_icp() -> None:
    """The pre-check inside `identity`: asked only for blank accounts that
    passed identity; an out verdict stops the account; everything else
    passes with a flag; the CSV and report carry the verdicts."""
    clients = find_fixtures.build_fixture_clients(_FIX, CONFIG)
    with tempfile.TemporaryDirectory() as tmp:
        (code, report), out, _err = _quiet(find_mod.identity_batch, accounts_file=_ACCOUNTS_TXT,
                                           label='idicp', runs_directory=tmp, clients=clients)
        check('icp: exits 0, balanced', (code, report.get('balanced')), (0, True))
        check('icp: three stages', [s['name'] for s in report['stages']],
              ['account', 'identity', 'icp'])
        icp = _stage(report, 'icp')
        check('icp: every account that passed identity arrives (the binned one does not)',
              (icp['arrived'], icp['passed']), (8, 7))
        check('icp: the out verdict stops, with the quote',
              [(s['id'], s['reason'], s['detail']) for s in icp['stopped']],
              [('acct:chicagoapartmentfinders.com', 'icp:out_not_pm',
                '"Free Apartment Locators in Chicago"')])
        check('icp: flags', sorted((f['id'], f['reason']) for f in icp['flags']), sorted([
            ('acct:irtliving.com', 'icp:in_icp'), ('acct:robbinspropertyllc.com', 'icp:in_icp'),
            ('acct:beaufort.rent', 'icp:in_icp'),
            ('acct:archwaycommunities.org', 'icp:unclear'),       # the model could not decide
            ('acct:artisanproperties.com', 'icp:unclear'),        # its quote is not on the page
            ('acct:oneshot-pm.com', 'icp:unclear'),               # not a JSON answer
            ('acct:cclmanagement.com', 'icp:status_set')]))       # Attio says In ICP: not asked
        asked = [u for t, u in clients['model'].calls if t == 'icp_verdict']
        check('icp: one call per blank confirmed account, nothing else asked',
              (len(asked), len(clients['model'].calls)), (7, 7))
        block = report['report']['icp']
        check('icp: report block', (block['asked'], block['verdicts'], block['not_asked'],
                                    block['out'], block['usd'], report['cost']['total_usd']),
              (7, {'in_icp': 3, 'out_not_pm': 1, 'unclear': 3}, {'icp_status set': 1},
               [{'domain': 'chicagoapartmentfinders.com', 'verdict': 'out_not_pm',
                 'evidence': 'Free Apartment Locators in Chicago'}], 0.007, 0.007))
        _hdr, rows = _rows(report['report']['identity_csv'])
        by = {r['company_domain']: r for r in rows}
        check('icp: CSV columns', [(d, by[d]['attio_icp_status'], by[d]['icp_verdict'],
                                    by[d]['icp_evidence'])
                                   for d in ('chicagoapartmentfinders.com', 'cclmanagement.com',
                                             'realestate-elevated.com')],
              [('chicagoapartmentfinders.com', '', 'out_not_pm',
                'Free Apartment Locators in Chicago'),
               ('cclmanagement.com', 'In ICP', '', ''), ('realestate-elevated.com', '', '', '')])
        check('icp: prints the out account',
              [line for line in out.splitlines() if line.startswith('[identity] icp  ')],
              ['[identity] icp  chicagoapartmentfinders.com: out_not_pm '
               '"Free Apartment Locators in Chicago"'])

        clients = find_fixtures.build_fixture_clients(_FIX, CONFIG)
        (code, report), _out, _err = _quiet(find_mod.identity_batch, accounts_file=_ACCOUNTS_TXT,
                                            label='idicp-cap', runs_directory=tmp,
                                            clients=clients, icp_cap_usd=0.0015)
        icp = _stage(report, 'icp')
        check('icp cap: the gate stops asking, the rest pass not_checked (never out)',
              (code, len(clients['model'].calls), report['report']['icp']['not_asked'],
               sorted(f['id'] for f in icp['flags'] if f['reason'] == 'icp:not_checked')),
              (0, 3, {'icp_status set': 1, 'budget': 4},
               ['acct:archwaycommunities.org', 'acct:artisanproperties.com',
                'acct:beaufort.rent', 'acct:oneshot-pm.com']))

        clients = find_fixtures.build_fixture_clients(_FIX, CONFIG)
        (code, report), _out, _err = _quiet(find_mod.identity_batch, accounts_file=_ACCOUNTS_TXT,
                                            label='idicp-recheck', runs_directory=tmp,
                                            clients=clients, icp_recheck=True)
        check('icp --icp-recheck: the account with a status is asked too, still flagged',
              (len(clients['model'].calls),
               sorted(f['reason'] for f in _stage(report, 'icp')['flags']
                      if f['id'] == 'acct:cclmanagement.com')),
              (8, ['icp:status_set', 'icp:unclear']))

        clients = find_fixtures.build_fixture_clients(_FIX, CONFIG)
        clients['model'] = None
        (code, report), _out, _err = _quiet(find_mod.identity_batch, accounts_file=_ACCOUNTS_TXT,
                                            label='idicp-nomodel', runs_directory=tmp,
                                            clients=clients)
        check('icp with no model: every account passes not_checked, nothing stops',
              (code, _stage(report, 'icp')['stopped'], report['report']['icp']['not_asked']),
              (0, [], {'icp_status set': 1, 'no model': 7}))


def test_name_in_homepage_text() -> None:
    """Bug 16 (2026-10-09): firms on vanity domains whose title names no
    firm write their name in the homepage body. Every meaningful word of
    the Attio name in the visible text confirms the account (`keep`,
    `site_text`); generic words alone, a missing word, or words only in a
    script never do. Bodies are short excerpts of the live homepages."""
    li = 'https://www.linkedin.com/company/'
    cases = (
        ('landlordaustin.com', 'RPM Reliable Property Management, Inc.',
         li + 'reliable-property-management-inc.',
         '<html><head><title>Home </title></head><body><p>Button</p><h2>RPM Reliable '
         'Property Management</h2><p>RPM Reliable Property Management, Inc., our name, '
         'says it all.</p></body></html>', ('keep', 'site_text')),
        ('inv-rel.com', 'Investment Realty, Inc. - Ft. Leonard Wood', li + 'investment-realty-inc',
         '<html><head><title>Real Estate and Apartment Complexes in Rolla and St. Robert'
         '</title></head><body><h1>Welcome to Investment Realty, Inc.!</h1><p>my wife was '
         'stationed in fort leonard wood base.</p></body></html>', ('keep', 'site_text')),
        ('899-rent.com', 'Louisiana Coastal Management', li + 'louisiana-coastal-management',
         '<html><head><title>Rent</title></head><body><h1>Welcome to LA COASTAL MANAGEMENT'
         '</h1><p>an American zoo located in New Orleans, Louisiana.</p></body></html>',
         ('keep', 'site_text')),
        # The live realestate-elevated.com (binned 2026-10-05 as an agent's site).
        ('realestate-elevated.com', 'Vision Real Estate & Property Management', None,
         '<html><head><title>Home - Emily Kelley</title></head><body><p>TWO STATES. ONE '
         'TRUSTED TEAM.</p><h1>Vision Real Estate &amp; Property Management</h1><p>A local, '
         'boutique real estate and property management</p></body></html>', ('keep', 'site_text')),
        # Generic words only: nothing distinctive to find (left for a human look).
        ('mgmtpmi.com', 'Property Management', li + 'rentpmi',
         '<html><head><meta property="og:site_name" content="Property Management, Inc">'
         '</head><body><p>Property Management, Inc</p></body></html>', ('unverified', '')),
        # One of the two distinctive words is missing from the page.
        ('899-rent.com', 'Louisiana Coastal Management', None,
         '<html><head><title>Rent</title></head><body><p>Welcome to Coastal Rentals</p>'
         '</body></html>', ('unverified', '')),
        # The words sit only in a script or a style block, never the visible text.
        ('landlordaustin.com', 'RPM Reliable Property Management, Inc.', None,
         '<html><head><title>Home</title><style>.rpm{}</style></head><body><script>'
         'var name = "RPM Reliable";</script><p>Austin homes</p></body></html>',
         ('unverified', '')),
    )
    for domain, name, page, html, want in cases:
        got = idm.site_identity(account(domain, name, page), html_page(html, f'https://{domain}/'))
        check(f'homepage text: {name} / {domain}', (got.name_action, got.confirmed_by), want)
    # A homepage not read has no text: still retry, never confirmed by it.
    got = idm.site_identity(account('899-rent.com', 'Louisiana Coastal Management'),
                            Page(status=403, url='https://899-rent.com/',
                                 text='<p>Louisiana Coastal Management</p>'))
    check('a 403 body is never read as homepage text', got.name_action, 'retry')
    # Attio's own name confirmed by the body never replaces a firm name the
    # homepage writes: the site's firm name still wins (`write`).
    got = idm.site_identity(account('irtliving.com', 'Highland Ridge Apartments'),
                            html_page('<title>IRT Living</title><p>Highland Ridge</p>'))
    check('a firm name on the homepage still beats the body text',
          (got.name_action, got.confirmed_by, got.site_name), ('write', 'site_name', 'IRT Living'))


TESTS = (
    test_real_name_cases, test_verification, test_candidates, test_review_cases, test_linkedin_rules,
    test_repair_unit, test_exa_repair_switches, test_label_account_text, test_find_batch, test_no_budget_no_repair_search,
    test_identity_command, test_binned_batch_cases, test_spelled_rules, test_page_rules,
    test_candidates_2026_10_08, test_retry_in_find, test_unread_history, test_retry_cap_in_find,
    test_retry_cap_in_identity_command, test_icp_unit, test_icp_prompt_commercial_and_reo,
    test_identity_command_icp,
    test_name_in_homepage_text,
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
