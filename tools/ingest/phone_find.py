"""
tools/ingest/phone_find.py — the mobile-number button (Luka, 2026-10-21).

A Record action workflow on the Attio `people` object (set up by hand in
Attio's workflow editor — no API for that part) puts a button on every
person record. Clicking it POSTs {record_id, email, linkedin_url} to the
ingest Lambda's `/phone/find` route (`deploy/lambda_handler.py`), which
calls `find_and_write` below.

Four-step waterfall, cheapest first, first hit wins — the order a 2026-10-21
hand test on 15 real `replied_leads` plus treg's own measured provider
reviews settled on (not a guess: see that session's research). Cost is
per FOUND number; a miss costs nothing on every one of these four:

    1. Apify `b2bsearch/email-to-phone`        ~$0.012  (needs email)
    2. treg, routed to Tomba                   ~$0.045  (email/domain/name/linkedin)
    3. Apify `parvenu/mobile-phone-enrichment`  ~$0.17   (needs a linkedin.com/in/<slug> URL —
                                                           an obfuscated ACwAA… id 404s, so this
                                                           step is skipped without a usable one)
    4. treg, routed to Prospeo                  ~$0.245  (email/domain/name/linkedin)
    5. Exa manual search                        ~$0.005-0.01/call, needs full_name

Steps 2 and 4 call treg's *routed* `treg.people.phone.find` endpoint with
`X-Treg-Route-Prefer` pinned to one provider and `X-Treg-Route-Waterfall: 0`
— so treg answers from exactly that provider, in our chosen order, rather
than running its own internal cheapest-first waterfall across all 15. The
routed endpoint's response shape (`output.phone`, `output.phone == null` on
a miss) is documented and stable regardless of which child serves it; the
two children's own raw shapes are not, and a 2026-10-21 hand test on
`parvenu` plus `LimaData`/`Aviato` reviews in the treg catalog showed real
providers billing a hit for a garbled or flat-wrong number — so a found
number here is never written as verified, only as found. That is the whole
reason for `phone_source`.

Step 5 (added 2026-10-23, after a live hand-test against 3 misses from the
`interested_leads` list found 2 of them manually — Sam Eddinger, Martin
Ensbury — that all 4 paid steps missed) runs one Exa search for `"<full
name>" <company domain> phone number contact` and extracts US-phone-shaped
substrings from the results. A candidate number is only ever returned when
it is **corroborated**: it shows up across 2+ distinct result domains, or
on a domain matching the person's own email domain (their employer's own
site, which is what resolved both Sam's and Martin's numbers). A single
source, or several candidates that each only clear the bar once, is a miss
— not a guess. This is exactly the judgment call that caught a real miss
live: the third `interested_leads` case (Brittany Pokorzynski) turned up
several plausible-looking consumer-data-broker numbers for similarly-named
people with no second source and no tie to her employer, and step 5
correctly returned nothing rather than pick one.

Writes, on a hit, straight to the person's Attio record:
  - `phone_numbers` — the standard field, already what Quo/OpenPhone's
    native Attio app dials from. No new attribute needed; `schema.py`
    confirmed it exists (type `phone-number`).
  - `phone_source` — a provenance note, created by `schema.py`'s `apply`
    (DESIRED["people"]): "<provider>, $<cost>, <date>, unverified". Luka's
    call (2026-10-21): write live immediately, no review gate — but never
    pretend a found number is a confirmed one.

A miss on all four writes nothing and returns `{"found": False}`; the
button produces no error, no write, nothing to undo.
"""
from __future__ import annotations

import datetime as _dt
import re
import urllib.parse
from dataclasses import dataclass, field

from .attio import Attio

# Per-step cost ceiling passed to Apify's maxTotalChargeUsd / treg's
# X-Treg-Route-Max-Cost. Generous relative to the real prices above —
# this is a per-click safety rail, not a budget.
_STEP_CEILING_USD = 1.0

# US phone shapes: (XXX) XXX-XXXX, XXX-XXX-XXXX, XXX.XXX.XXXX, a bare
# +1XXXXXXXXXX run. Deliberately not fancier than this — a false positive
# costs nothing on its own; the corroboration rule in _step5 is what keeps
# a stray 10-digit run (a zip+4, a date range) from ever being written.
_PHONE_RE = re.compile(r'(?<!\d)(?:\+?1[\s.\-]?)?\(?(\d{3})\)?[\s.\-]?(\d{3})[\s.\-]?(\d{4})(?!\d)')


def _finder_modules():
    """tools/finder's Apify client and treg client, tools/research's Exa
    client: `tools.finder`/`tools.research` locally, the top-level
    `finder`/`research` packages the deploy zip ships beside `ingest`
    (same fallback as `referrals.finder_modules`; `treg.py` and the whole
    `research` package must be in deploy.sh's copy list — `treg.py` isn't
    one of the four files already shipped for the referral title lookup,
    and `research` isn't shipped at all yet)."""
    try:
        from ..finder.apify import ApifyClient, ApifyError
        from ..finder.treg import TregClient
        from ..research.exa import Exa
    except (ImportError, ValueError):
        from finder.apify import ApifyClient, ApifyError  # type: ignore[no-redef]
        from finder.treg import TregClient  # type: ignore[no-redef]
        from research.exa import Exa  # type: ignore[no-redef]
    return ApifyClient, ApifyError, TregClient, Exa


@dataclass
class PhoneFindResult:
    found: bool
    phone: str | None = None
    provider: str | None = None
    cost_usd: float = 0.0
    steps: list[dict] = field(default_factory=list)   # every step tried, for the Lambda log
    write: dict | None = None                          # {"applied": bool} once attempted
    error: str | None = None


def _step_log(step: str, found: bool, cost_usd: float = 0.0, detail: str = "") -> dict:
    return {"step": step, "found": found, "cost_usd": round(cost_usd, 4), "detail": detail[:200]}


def _is_vanity_linkedin_url(url: str | None) -> bool:
    """`parvenu` only resolves a public vanity slug
    (`linkedin.com/in/jerry-belair-5083236`); the obfuscated member-id form
    Attio sometimes carries (`linkedin.com/in/ACwAA…`) 404s every time —
    confirmed live, 2026-10-21: 8 of 8 obfuscated urls came back empty.
    Skip the step rather than pay for a call that can't work."""
    if not url or "linkedin.com/in/" not in url:
        return False
    slug = url.rsplit("/in/", 1)[-1].strip("/")
    return bool(slug) and not slug.startswith("ACwAA") and not slug.startswith("ACoAA")


def _step1_apify_email_to_phone(apify: ApifyClient, email: str) -> tuple[str | None, float, str]:
    run = apify.run_actor(
        "b2bsearch/email-to-phone", {"emails": [email]},
        max_charge_usd=_STEP_CEILING_USD, timeout_s=45,
    )
    if run.status != "SUCCEEDED" or not run.items:
        return None, run.usd, run.error or "no items"
    item = run.items[0]
    if item.get("_status") == "found" and item.get("primaryPhone"):
        return item["primaryPhone"], run.usd, "found"
    return None, run.usd, str(item.get("_status") or "miss")


def _step3_apify_parvenu(apify: ApifyClient, linkedin_url: str) -> tuple[str | None, float, str]:
    run = apify.run_actor(
        "parvenu/mobile-phone-enrichment", {"linkedinUrl": linkedin_url},
        max_charge_usd=_STEP_CEILING_USD, timeout_s=45,
    )
    if run.status != "SUCCEEDED" or not run.items:
        return None, run.usd, run.error or "no items"
    item = run.items[0]
    if item.get("success") and item.get("mobile_number"):
        return item["mobile_number"], run.usd, "found"
    return None, run.usd, str(item.get("message") or "miss")


def _treg_routed_phone(treg: TregClient, *, prefer: str, email: str | None,
                        linkedin_url: str | None, full_name: str | None,
                        domain: str | None, tag: str) -> tuple[str | None, float, str]:
    body = {}
    if linkedin_url:
        body["linkedin_url"] = linkedin_url
    if email:
        body["email"] = email
    if domain:
        body["domain"] = domain
    if full_name:
        body["full_name"] = full_name
    resp = treg.call(
        "treg.people.phone.find", method="POST", body=body, tag=tag,
        max_cost_usd=_STEP_CEILING_USD,
        headers={"X-Treg-Route-Prefer": prefer, "X-Treg-Route-Waterfall": "0"},
    )
    if not resp.ok or not isinstance(resp.body, dict):
        return None, resp.cost_usd, f"treg {prefer}: {resp.status} {resp.text[:150]}"
    phone = (resp.body.get("output") or {}).get("phone")
    served_by = (resp.body.get("_treg") or {}).get("served_by")
    if phone:
        return phone, resp.cost_usd, f"found via {served_by or prefer}"
    return None, resp.cost_usd, "miss"


def _domain(url: str) -> str:
    try:
        host = urllib.parse.urlparse(url).netloc.lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _step5_exa_manual(exa, *, full_name: str | None, email: str | None,
                       domain: str | None) -> tuple[str | None, float, str]:
    """One Exa search, then the corroboration rule described in the module
    docstring: a candidate number only counts with a second, independent
    domain behind it, or a match to the person's own company domain.
    Anything else — including several candidates that each only clear the
    bar once — is a miss, never a guess."""
    if not full_name:
        return None, 0.0, "no full_name to search"
    query = f'"{full_name}" {domain or ""} phone number contact'.strip()
    try:
        results = exa.search(query, num_results=5)
    except Exception as e:  # ExaError / ExaCreditsExhausted / anything else
        return None, (exa.last_cost or 0.0), f"exa: {e}"
    cost = exa.last_cost or 0.0

    by_number: dict[str, set[str]] = {}
    for r in results:
        src_domain = _domain(r.get("url", ""))
        text = f"{r.get('title', '')} {r.get('text', '')}"
        for a, b, c in _PHONE_RE.findall(text):
            by_number.setdefault(f"+1{a}{b}{c}", set()).add(src_domain)

    corroborated = {
        num: domains for num, domains in by_number.items()
        if len(domains) >= 2 or (domain and domain.lower() in domains)
    }
    if len(corroborated) == 1:
        num, domains = next(iter(corroborated.items()))
        return num, cost, f"corroborated via {sorted(domains)}"
    if len(corroborated) > 1:
        return None, cost, f"{len(corroborated)} conflicting corroborated candidates, not guessing"
    return None, cost, "no corroborated candidate"


def find_and_write(
    *, record_id: str, email: str | None, linkedin_url: str | None = None,
    full_name: str | None = None, attio: Attio, apify: ApifyClient | None = None,
    treg: TregClient | None = None, exa=None,
) -> PhoneFindResult:
    """Run the waterfall for one person, write the first hit, return the
    full result (every step tried, so the Lambda log shows exactly what ran
    and what it cost even on a miss). Never raises for a step that simply
    failed or missed — only a programming error (no email AND no
    linkedin_url to work with) is refused outright."""
    if not email and not linkedin_url:
        return PhoneFindResult(found=False, error="need email or linkedin_url")

    ApifyClient, ApifyError, TregClient, Exa = _finder_modules()
    apify = apify or ApifyClient(timeout_s=45)
    treg = treg or TregClient.from_env(max_cost_usd=_STEP_CEILING_USD)
    exa = exa or Exa()
    domain = email.split("@", 1)[1] if email and "@" in email else None

    result = PhoneFindResult(found=False)
    phone: str | None = None
    provider = ""
    cost = 0.0

    if email:
        try:
            phone, cost, detail = _step1_apify_email_to_phone(apify, email)
        except ApifyError as e:
            phone, cost, detail = None, 0.0, str(e)
        result.steps.append(_step_log("apify:b2bsearch", bool(phone), cost, detail))
        if phone:
            provider = "b2bsearch"

    if not phone and treg is not None:
        phone, cost, detail = _treg_routed_phone(
            treg, prefer="tomba", email=email, linkedin_url=linkedin_url,
            full_name=full_name, domain=domain, tag="phone_find:tomba",
        )
        result.steps.append(_step_log("treg:tomba", bool(phone), cost, detail))
        if phone:
            provider = "tomba"

    if not phone and _is_vanity_linkedin_url(linkedin_url):
        try:
            phone, cost, detail = _step3_apify_parvenu(apify, linkedin_url)
        except ApifyError as e:
            phone, cost, detail = None, 0.0, str(e)
        result.steps.append(_step_log("apify:parvenu", bool(phone), cost, detail))
        if phone:
            provider = "parvenu"

    if not phone and treg is not None:
        phone, cost, detail = _treg_routed_phone(
            treg, prefer="prospeo", email=email, linkedin_url=linkedin_url,
            full_name=full_name, domain=domain, tag="phone_find:prospeo",
        )
        result.steps.append(_step_log("treg:prospeo", bool(phone), cost, detail))
        if phone:
            provider = "prospeo"

    if not phone and exa is not None:
        phone, cost, detail = _step5_exa_manual(exa, full_name=full_name, email=email, domain=domain)
        result.steps.append(_step_log("exa:manual", bool(phone), cost, detail))
        if phone:
            provider = "exa"

    if not phone:
        return result

    result.found = True
    result.phone = phone
    result.provider = provider
    result.cost_usd = cost

    note = f"{provider}, ${cost:.3f}, {_dt.date.today().isoformat()}, unverified"
    try:
        attio.merge("people", record_id, {
            "phone_numbers": [{"original_phone_number": phone, "country_code": "US"}],
            "phone_source": note,
        })
        result.write = {"applied": not attio.dry_run}
    except Exception as e:  # never let a write failure hide a found number from the caller
        result.write = {"applied": False, "error": str(e)[:300]}
    return result
