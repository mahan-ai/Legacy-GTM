"""
The ICP pre-check (2026-10-08): is the firm at this domain a long-term
residential property manager? One cheap-model call on the homepage text
the identity station already fetched, answering one of a closed set.

Why it exists: accounts with a blank `icp_status` are eligible for a batch
(fc2677d), and they are where most bad accounts come from. About 14% of the
accounts the 2026-10-06..08 batches picked turned out commercial, HOA,
short-term rental or not a property manager at all, found only after the
find and listing research had been paid for. Reading the homepage first
costs about $0.0002 an account.

    VERDICTS        in_icp, out_commercial, out_hoa, out_str, out_not_pm, unclear
    page_text(home) the text the model reads: title, meta description, visible text
    check(...)      -> Verdict(verdict, evidence, detail, usd)

Rules (Luka, 2026-10-08): HOA / community-association, vacation-rental and
commercial-only firms are out (shopping centers, office, industrial, a
"commercial real estate firm" that names no residential rentals; bug hunt
2026-10-19 P4); long-term residential rentals (single-family
or multifamily, third-party managers and owner-operators) are in. A firm
that does both is in. Public housing authorities, nonprofit housing
agencies and senior-living providers are out_not_pm (Luka, 2026-10-08), and
so are banks, servicers and REO (bank-owned home) managers working for them
(2026-10-19 P4). Fail closed: a reply outside the closed set, an out
verdict without a quote that is on the page, a failed call, all read
`unclear` or blank, never out. Nothing here writes anywhere: the verdict
leaves through the identity CSV and `tools.ingest.run identity --apply`
writes it to blank accounts only.
"""
from __future__ import annotations

import html as html_mod
import json
import re
from dataclasses import dataclass

from .http import Page
from .model import ModelError, parse_json_object
from .teampage import html_to_text

VERDICTS = ('in_icp', 'out_commercial', 'out_hoa', 'out_str', 'out_not_pm', 'unclear')
OUT = frozenset(v for v in VERDICTS if v.startswith('out_'))
MAX_CHARS = 4000
TASK = 'icp_verdict'

SYSTEM = (
    'You read the homepage of a company and decide whether it is a long-term residential '
    'property manager. Reply with one JSON object and nothing else:\n'
    '{"verdict": "<one of: in_icp, out_commercial, out_hoa, out_str, out_not_pm, unclear>", '
    '"evidence": "<a short phrase copied word for word from the page text>"}\n\n'
    'in_icp: the company manages long-term residential rentals (single-family homes, condos, '
    'townhomes, apartments or multifamily communities leased for months or years), either for '
    'property owners (third-party property management) or as the owner-operator of its own '
    'rental homes or apartment communities. A company that also does sales, association or '
    'commercial work is in_icp when long-term residential rentals are a real part of what it '
    'does.\n'
    'out_commercial: it manages only commercial property (office, retail, shopping centers, '
    'industrial, medical, self-storage) and no residential rentals. A commercial real estate '
    'firm (leasing, development, tenant improvements, investment) whose page names no '
    'residential rentals is out_commercial, not unclear.\n'
    'out_hoa: it manages only homeowner, condominium or community associations, not rentals.\n'
    'out_str: it manages only vacation or short-term rentals (nightly or weekly stays, Airbnb or '
    'VRBO hosting).\n'
    'out_not_pm: it does not manage rental property at all (for example a brokerage that only '
    'sells homes, a builder, a lender, a vendor or software company, a law firm, a directory, a '
    'parked or for-sale domain, a bank, lender or loan servicer, or a firm that manages '
    'bank-owned or foreclosed (REO) homes for banks and servicers: asset management, property '
    'preservation or field services), or it is a public housing authority, a nonprofit housing '
    'agency or a senior-living provider, even if it leases homes, or it operates only outside '
    'the United States.\n'
    'unclear: the page does not say enough to decide.\n\n'
    'Choose an out_ verdict only when the page clearly shows that is the whole business. If you '
    'are not sure, answer unclear. The evidence must be copied exactly from the page text.'
)

_META_DESCRIPTION = re.compile(
    r'<meta\s+[^>]*(?:name|property)\s*=\s*["\'](?:og:)?description["\'][^>]*>', re.IGNORECASE)
_CONTENT = re.compile(r'content\s*=\s*(["\'])(.*?)\1', re.IGNORECASE | re.DOTALL)


@dataclass
class Verdict:
    verdict: str        # one of VERDICTS, or '' when the model was not asked or did not answer
    evidence: str       # the page phrase the model quoted (empty when none)
    detail: str         # why, for the ledger and the CSV
    usd: float | None   # OpenRouter's usage.cost when it reported one


def _description(html: str) -> str:
    for tag in _META_DESCRIPTION.findall(html or ''):
        match = _CONTENT.search(tag)
        if match and match.group(2).strip():
            return ' '.join(html_mod.unescape(match.group(2)).split())
    return ''


def page_text(home: Page | None, *, max_chars: int = MAX_CHARS) -> str:
    """What the model reads: the meta description, then the visible text
    (the <title> leads it), cut at `max_chars`. Empty when the page has no
    text to read."""
    if home is None or home.status != 200 or not home.text:
        return ''
    parts = [_description(home.text), html_to_text(home.text)]
    return '\n'.join(p for p in parts if p)[:max_chars]


def prompt(name: str, domain: str, text: str) -> str:
    """The user message. Line 2 ends with '(<domain>)', the shape every
    finder prompt has, so `FixtureModel` can answer by domain."""
    return f'TASK: {TASK}\nACCOUNT: {name} ({domain})\nPAGE TEXT:\n{text}'


def _squash(value: str) -> str:
    return ' '.join(re.findall(r'[a-z0-9]+', (value or '').casefold()))


def parse(reply: str, text: str) -> tuple[str, str, str]:
    """(verdict, evidence, detail) from the model's reply. Fail closed: no
    JSON object, a verdict outside the closed set, or an in/out verdict
    whose evidence is not on the page all read `unclear`."""
    obj = parse_json_object(reply)
    if obj is None:
        return 'unclear', '', f'reply was not a JSON object: {(reply or "")[:120]!r}'
    verdict = str(obj.get('verdict') or '').strip().casefold()
    evidence = ' '.join(str(obj.get('evidence') or '').split())[:200]
    if verdict not in VERDICTS:
        return 'unclear', evidence, f'verdict {verdict!r} is not in the closed set'
    if verdict == 'unclear':
        return 'unclear', evidence, 'the model could not decide'
    if not _squash(evidence) or _squash(evidence) not in _squash(text):
        return 'unclear', evidence, f'{verdict} without a quote on the page ({evidence[:80]!r})'
    return verdict, evidence, f'"{evidence}"'


def check(name: str, domain: str, home: Page | None, *, model,
          max_chars: int = MAX_CHARS) -> Verdict:
    """One account. `model` is the finder's seam (`chat(system, user) ->
    (text, usd)`); a page with no text is never sent. Never raises: a failed
    call is a blank verdict with the reason in `detail`."""
    text = page_text(home, max_chars=max_chars)
    if not text.strip():
        return Verdict('', '', 'no text on the homepage', None)
    try:
        reply, usd = model.chat(SYSTEM, prompt(name, domain, text))
    except ModelError as error:
        return Verdict('', '', f'model error: {str(error)[:160]}', None)
    except Exception as error:  # noqa: BLE001 — one account's failure never stops the batch
        return Verdict('', '', f'model error: {type(error).__name__}: {str(error)[:120]}', None)
    verdict, evidence, detail = parse(reply, text)
    return Verdict(verdict, evidence, detail, usd)


def fixture_reply(answer: dict | None) -> str:
    """The reply `FixtureModel` gives for a fixture answer (a dict, or
    nothing: the model could not decide)."""
    return json.dumps(answer or {'verdict': 'unclear', 'evidence': ''})
