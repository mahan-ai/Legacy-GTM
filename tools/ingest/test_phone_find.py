"""
Tests for the mobile-number button's waterfall (phone_find.py, 2026-10-21).
No network: fake Apify/treg clients, scripted per step, record every call
so the tests can assert the waterfall stopped at the first hit and never
paid for a step it didn't need.

    python3 -m tools.ingest.test_phone_find
"""
from __future__ import annotations

import sys

from .phone_find import _is_vanity_linkedin_url, _step5_exa_manual, find_and_write
from ..finder.apify import ApifyError

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ------------------------------------------------------------------- fakes

class _Run:
    def __init__(self, status="SUCCEEDED", items=None, usd=0.0, error=None):
        self.status, self.items, self.usd, self.error = status, items or [], usd, error


class FakeApify:
    """One scripted `_Run` per actor, consumed in call order."""

    def __init__(self, **answers: list[_Run]) -> None:
        self._queues = {k.replace("_", "/", 1): list(v) for k, v in answers.items()}
        self.calls: list[tuple[str, dict]] = []

    def run_actor(self, actor, input, *, max_charge_usd=None, timeout_s=None):
        self.calls.append((actor, input))
        queue = self._queues.get(actor, [])
        return queue.pop(0) if queue else _Run(status="SUCCEEDED", items=[])


class _TregResp:
    def __init__(self, ok=True, body=None, cost_usd=0.0, status=200, text=""):
        self.ok, self.body, self.cost_usd, self.status, self.text = ok, body, cost_usd, status, text


class FakeTreg:
    """One scripted `_TregResp` per X-Treg-Route-Prefer value, consumed in order."""

    def __init__(self, **answers: list[_TregResp]) -> None:
        self._queues = {k: list(v) for k, v in answers.items()}
        self.calls: list[tuple[str, str, dict]] = []

    def call(self, endpoint, *, method="GET", body=None, tag="", max_cost_usd=None, headers=None):
        prefer = (headers or {}).get("X-Treg-Route-Prefer", "")
        self.calls.append((endpoint, prefer, body or {}))
        queue = self._queues.get(prefer, [])
        return queue.pop(0) if queue else _TregResp(ok=True, body={"output": {"phone": None}})


class FakeExa:
    """One scripted result list (or an error), records every query asked."""

    def __init__(self, results=None, cost: float = 0.0, raises: Exception | None = None) -> None:
        self._results = results if results is not None else []
        self._raises = raises
        self.last_cost = cost
        self.queries: list[str] = []

    def search(self, query, *, num_results=None):
        self.queries.append(query)
        if self._raises:
            raise self._raises
        return self._results


def _exa_hit(url: str, text: str = "", title: str = "") -> dict:
    return {"url": url, "title": title, "text": text}


class FakeAttio:
    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.merges: list[tuple[str, str, dict]] = []

    def merge(self, obj, record_id, values):
        self.merges.append((obj, record_id, values))
        return {"ok": True}


MISS_RUN = _Run(status="SUCCEEDED", items=[{"_status": "not_found"}])
MISS_TREG = _TregResp(ok=True, body={"output": {"phone": None}, "_treg": {"served_by": None}})

# ------------------------------------------------------------------ vanity url

def test_vanity_linkedin_url() -> None:
    check("plain vanity slug", _is_vanity_linkedin_url(
        "https://www.linkedin.com/in/jerry-belair-5083236"), True)
    check("obfuscated ACwAA id", _is_vanity_linkedin_url(
        "https://www.linkedin.com/in/ACwAAACtaPQByOtDie-o5hitHU18offi_QuhYAU"), False)
    check("obfuscated ACoAA id", _is_vanity_linkedin_url(
        "https://www.linkedin.com/in/ACoAAACtaPQByOtDie-o5hitHU18offi_QuhYAU"), False)
    check("no url", _is_vanity_linkedin_url(None), False)
    check("not a linkedin url", _is_vanity_linkedin_url("https://example.com/in/x"), False)


# ------------------------------------------------------------------ waterfall

def test_step1_hit_skips_everything_else() -> None:
    apify = FakeApify(**{"b2bsearch_email-to-phone": [
        _Run(status="SUCCEEDED", items=[{"_status": "found", "primaryPhone": "+16167743500"}], usd=0.012)]})
    treg = FakeTreg()
    exa = FakeExa()
    attio = FakeAttio()
    result = find_and_write(record_id="r1", email="a@firm.com",
                            linkedin_url="https://www.linkedin.com/in/jerry-belair-5083236",
                            attio=attio, apify=apify, treg=treg, exa=exa)
    check("found", result.found, True)
    check("phone", result.phone, "+16167743500")
    check("provider", result.provider, "b2bsearch")
    check("only one apify call", len(apify.calls), 1)
    check("no treg calls", len(treg.calls), 0)
    check("no exa calls", len(exa.queries), 0)
    check("merge called once", len(attio.merges), 1)
    obj, record_id, values = attio.merges[0]
    check("merge object", obj, "people")
    check("merge record_id", record_id, "r1")
    check("merge writes phone_numbers", values["phone_numbers"],
          [{"original_phone_number": "+16167743500", "country_code": "US"}])
    check("phone_source names provider", "b2bsearch" in values["phone_source"], True)
    check("write applied", result.write, {"applied": True})


def test_falls_through_to_tomba() -> None:
    apify = FakeApify(**{"b2bsearch_email-to-phone": [MISS_RUN]})
    treg = FakeTreg(tomba=[_TregResp(ok=True, body={
        "output": {"phone": "+14015551234"}, "_treg": {"served_by": "tomba"}}, cost_usd=0.045)])
    attio = FakeAttio()
    result = find_and_write(record_id="r2", email="b@firm.com", attio=attio, apify=apify, treg=treg,
                            exa=FakeExa())
    check("found", result.found, True)
    check("phone", result.phone, "+14015551234")
    check("provider", result.provider, "tomba")
    check("steps tried", [s["step"] for s in result.steps], ["apify:b2bsearch", "treg:tomba"])
    check("tomba preferred, not prospeo", treg.calls[0][1], "tomba")


def test_skips_parvenu_without_vanity_url_then_hits_prospeo() -> None:
    apify = FakeApify(**{"b2bsearch_email-to-phone": [MISS_RUN]})
    treg = FakeTreg(
        tomba=[MISS_TREG],
        prospeo=[_TregResp(ok=True, body={
            "output": {"phone": "+19175551234"}, "_treg": {"served_by": "prospeo"}}, cost_usd=0.245)],
    )
    attio = FakeAttio()
    # An obfuscated member-id URL: step 3 (parvenu) must be skipped, not attempted.
    result = find_and_write(
        record_id="r3", email="c@firm.com",
        linkedin_url="https://www.linkedin.com/in/ACwAAbogus",
        attio=attio, apify=apify, treg=treg, exa=FakeExa(),
    )
    check("found", result.found, True)
    check("provider", result.provider, "prospeo")
    check("apify called once (b2bsearch only, parvenu skipped)", len(apify.calls), 1)
    check("steps tried", [s["step"] for s in result.steps],
          ["apify:b2bsearch", "treg:tomba", "treg:prospeo"])


def test_full_miss_writes_nothing() -> None:
    apify = FakeApify(**{"b2bsearch_email-to-phone": [MISS_RUN],
                         "parvenu_mobile-phone-enrichment": [
                             _Run(status="SUCCEEDED", items=[{"success": False, "message": "no match"}])]})
    treg = FakeTreg(tomba=[MISS_TREG], prospeo=[MISS_TREG])
    exa = FakeExa(results=[])  # no results at all -> no candidates, no corroboration possible
    attio = FakeAttio()
    result = find_and_write(
        record_id="r4", email="d@firm.com", full_name="D Four",
        linkedin_url="https://www.linkedin.com/in/real-vanity-slug-1",
        attio=attio, apify=apify, treg=treg, exa=exa,
    )
    check("found", result.found, False)
    check("phone", result.phone, None)
    check("no write attempted", result.write, None)
    check("no merge calls", len(attio.merges), 0)
    check("all five steps tried", len(result.steps), 5)
    check("exa was queried", len(exa.queries), 1)


def test_apify_error_is_caught_and_waterfall_continues() -> None:
    class _RaisingApify(FakeApify):
        def run_actor(self, actor, input, *, max_charge_usd=None, timeout_s=None):
            if actor == "b2bsearch/email-to-phone":
                raise ApifyError("transport blew up")
            return super().run_actor(actor, input, max_charge_usd=max_charge_usd, timeout_s=timeout_s)

    apify = _RaisingApify()
    treg = FakeTreg(tomba=[_TregResp(ok=True, body={
        "output": {"phone": "+12125551234"}, "_treg": {"served_by": "tomba"}}, cost_usd=0.045)])
    attio = FakeAttio()
    result = find_and_write(record_id="r5", email="e@firm.com", attio=attio, apify=apify, treg=treg,
                            exa=FakeExa())
    check("found despite step-1 error", result.found, True)
    check("provider", result.provider, "tomba")
    check("step-1 logged as a miss, not raised", result.steps[0]["found"], False)
    check("step-1 detail carries the error", "transport blew up" in result.steps[0]["detail"], True)


def test_no_identifiers_refused_without_calling_anything() -> None:
    apify = FakeApify()
    treg = FakeTreg()
    exa = FakeExa()
    attio = FakeAttio()
    result = find_and_write(record_id="r6", email=None, linkedin_url=None,
                            attio=attio, apify=apify, treg=treg, exa=exa)
    check("found", result.found, False)
    check("error set", bool(result.error), True)
    check("nothing called", (len(apify.calls), len(treg.calls), len(exa.queries), len(attio.merges)),
          (0, 0, 0, 0))


def test_dry_run_reported_as_not_applied() -> None:
    apify = FakeApify(**{"b2bsearch_email-to-phone": [
        _Run(status="SUCCEEDED", items=[{"_status": "found", "primaryPhone": "+16167743500"}])]})
    treg = FakeTreg()
    attio = FakeAttio(dry_run=True)
    result = find_and_write(record_id="r7", email="f@firm.com", attio=attio, apify=apify, treg=treg,
                            exa=FakeExa())
    check("merge still called (attio.py owns the dry-run skip)", len(attio.merges), 1)
    check("write reports not applied", result.write, {"applied": False})


# ------------------------------------------------------------------ step 5 (Exa)

def test_exa_step_corroborated_via_two_domains() -> None:
    exa = FakeExa(results=[
        _exa_hit("https://meetbeagle.com/x", text="Phone 860-254-7343"),
        _exa_hit("https://opencorpdata.com/y", text="Telephone 8602547343"),
    ], cost=0.006)
    phone, cost, detail = _step5_exa_manual(exa, full_name="Sam Eddinger", email="sam@ironcladpm.com",
                                            domain="ironcladpm.com")
    check("found", phone, "+18602547343")
    check("cost passed through", cost, 0.006)
    check("detail names both domains", "meetbeagle.com" in detail and "opencorpdata.com" in detail, True)
    check("one query sent", exa.queries, ['"Sam Eddinger" ironcladpm.com phone number contact'])


def test_exa_step_corroborated_via_own_company_domain() -> None:
    exa = FakeExa(results=[
        _exa_hit("https://weststarproperty.com/team", text="Martin Ensbury Phone:: (310) 880-0132"),
    ])
    phone, cost, detail = _step5_exa_manual(exa, full_name="Martin Ensbury", email="martin@weststarproperty.com",
                                            domain="weststarproperty.com")
    check("found via own-domain match", phone, "+13108800132")


def test_exa_step_single_source_is_a_miss() -> None:
    exa = FakeExa(results=[
        _exa_hit("https://officialusa.com/z", text="Brittney Pokorzynski phone (616) 826-9440"),
    ])
    phone, cost, detail = _step5_exa_manual(exa, full_name="Brittany Pokorzynski", email="b@pure-rem.com",
                                            domain="pure-rem.com")
    check("single uncorroborated source is a miss, not a guess", phone, None)
    check("detail says why", detail, "no corroborated candidate")


def test_exa_step_conflicting_candidates_is_a_miss() -> None:
    exa = FakeExa(results=[
        _exa_hit("https://a.com/1", text="(616) 826-9440"),
        _exa_hit("https://b.com/1", text="(616) 826-9440"),
        _exa_hit("https://c.com/1", text="(616) 340-8308"),
        _exa_hit("https://d.com/1", text="(616) 340-8308"),
    ])
    phone, cost, detail = _step5_exa_manual(exa, full_name="Brittany Pokorzynski", email=None, domain=None)
    check("two equally-corroborated candidates refuses to pick one", phone, None)
    check("detail explains the conflict", "conflicting" in detail, True)


def test_exa_step_no_full_name_skips_search() -> None:
    exa = FakeExa()
    phone, cost, detail = _step5_exa_manual(exa, full_name=None, email="x@y.com", domain="y.com")
    check("refused without calling exa", (phone, len(exa.queries)), (None, 0))


def test_exa_step_handles_search_error() -> None:
    exa = FakeExa(raises=RuntimeError("exa: credits exhausted"), cost=0.0)
    phone, cost, detail = _step5_exa_manual(exa, full_name="Someone", email=None, domain=None)
    check("error treated as a miss, not raised", phone, None)
    check("error surfaced in detail", "credits exhausted" in detail, True)


def test_find_and_write_reaches_step5_and_writes_on_hit() -> None:
    apify = FakeApify(**{"b2bsearch_email-to-phone": [MISS_RUN]})
    treg = FakeTreg(tomba=[MISS_TREG], prospeo=[MISS_TREG])
    exa = FakeExa(results=[
        _exa_hit("https://meetbeagle.com/x", text="Phone 860-254-7343"),
        _exa_hit("https://opencorpdata.com/y", text="Telephone 8602547343"),
    ], cost=0.006)
    attio = FakeAttio()
    result = find_and_write(record_id="r8", email="sam@ironcladpm.com", full_name="Sam Eddinger",
                            attio=attio, apify=apify, treg=treg, exa=exa)
    check("found via exa", result.found, True)
    check("phone", result.phone, "+18602547343")
    check("provider", result.provider, "exa")
    check("steps tried", [s["step"] for s in result.steps],
          ["apify:b2bsearch", "treg:tomba", "treg:prospeo", "exa:manual"])
    check("merge called once", len(attio.merges), 1)
    note = attio.merges[0][2]["phone_source"]
    check("phone_source names exa", "exa" in note, True)


TESTS = (
    test_vanity_linkedin_url,
    test_step1_hit_skips_everything_else,
    test_falls_through_to_tomba,
    test_skips_parvenu_without_vanity_url_then_hits_prospeo,
    test_full_miss_writes_nothing,
    test_apify_error_is_caught_and_waterfall_continues,
    test_no_identifiers_refused_without_calling_anything,
    test_dry_run_reported_as_not_applied,
    test_exa_step_corroborated_via_two_domains,
    test_exa_step_corroborated_via_own_company_domain,
    test_exa_step_single_source_is_a_miss,
    test_exa_step_conflicting_candidates_is_a_miss,
    test_exa_step_no_full_name_skips_search,
    test_exa_step_handles_search_error,
    test_find_and_write_reaches_step5_and_writes_on_hit,
)


def main() -> int:
    for t in TESTS:
        try:
            t()
        except Exception as e:
            FAILURES.append(f"{t.__name__} raised {e.__class__.__name__}: {e}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} phone_find tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
