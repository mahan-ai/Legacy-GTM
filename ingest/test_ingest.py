"""
Tests for the ingest pipeline. No network, no dependencies:

    python3 -m ingest.test_ingest

Every case here is a bug that actually shipped and was found by running against
real data rather than by reading the code. They are regression locks, not
coverage theatre — each one was silent: no error, no crash, just quietly wrong
records in the CRM.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass

from .enrich import classify
from .normalize import (
    Row, clean_domain, clean_email, clean_linkedin, clean_person_name,
    company_match_key, linkedin_variants, normalize,
)

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ---------------------------------------------------------------- linkedin

def test_linkedin() -> None:
    # THE BUG: stripping `www.` made every LinkedIn lookup miss, because all 277
    # sampled Attio records store `https://www.linkedin.com/...`. The cascade
    # silently degraded to email-only — the single-key fragility that duplicated
    # Victor Valenzuela.
    check("keeps www",
          clean_linkedin("http://www.linkedin.com/in/eric-adler-12468b91"),
          "https://www.linkedin.com/in/eric-adler-12468b91")
    check("adds www when absent",
          clean_linkedin("linkedin.com/in/foo"),
          "https://www.linkedin.com/in/foo")
    check("strips query and trailing slash",
          clean_linkedin("https://www.linkedin.com/in/foo/?utm_source=x"),
          "https://www.linkedin.com/in/foo")
    check("folds country subdomains",
          clean_linkedin("https://uk.linkedin.com/in/foo"),
          "https://www.linkedin.com/in/foo")
    check("lowercases", clean_linkedin("HTTPS://WWW.LinkedIn.com/IN/Foo"),
          "https://www.linkedin.com/in/foo")
    check("rejects non-linkedin", clean_linkedin("https://twitter.com/in/foo"), None)
    check("rejects bare host", clean_linkedin("https://www.linkedin.com"), None)
    check("variants include canonical first",
          linkedin_variants("https://www.linkedin.com/in/foo")[0],
          "https://www.linkedin.com/in/foo")


# ------------------------------------------------------------------- email

def test_email() -> None:
    check("lowercase + trim", clean_email("  Eric.A@Compass.COM "), "eric.a@compass.com")
    check("takes first of several", clean_email("a@x.com,b@y.com"), "a@x.com")
    check("empty is None", clean_email("   "), None)


# ------------------------------------------------------------------ domain

def test_domain() -> None:
    check("strips protocol and www", clean_domain("http://www.Compass.com/about"), "compass.com")
    check("strips port", clean_domain("example.com:8080"), "example.com")
    check("from an email", clean_domain("someone@acme.co.uk"), "acme.co.uk")
    check("bare host passes through", clean_domain("acme.com"), "acme.com")
    # Real value from the Ample Leads file — a dot lost upstream. Left unchecked
    # it becomes its own Attio account and never matches anything again.
    check("no-dot host rejected", clean_domain("http://www.cgpincrecom"), None)
    check("junk rejected", clean_domain("n/a"), None)
    check("subdomain kept", clean_domain("https://careers.acme.co.uk"), "careers.acme.co.uk")


# -------------------------------------------------------------------- name

def test_name() -> None:
    check("ALL CAPS is title-cased", clean_person_name("JOHN SMITH")[0], "John Smith")
    check("strips prefix and suffix", clean_person_name("Dr. Jane Doe, PhD")[0], "Jane Doe")
    check("splits first/last", clean_person_name("Jane Doe")[1:], ("Jane", "Doe"))
    # Mixed case is left alone so McDonald and van der Berg survive title-casing.
    check("preserves internal caps", clean_person_name("Ronald McDonald")[0], "Ronald McDonald")
    check("company key drops suffixes", company_match_key("Acme Holdings, LLC"), "acme")


# ------------------------------------------------------------------ enrich

def test_enrich() -> None:
    # Order matters: narrow patterns must beat broad ones.
    check("VP beats owner", classify("VP of Property Management").seniority, "VP/Director")
    check("function beats level", classify("VP of Property Management").role_type,
          "Property Management")
    check("chief -> C-suite", classify("Chief Operating Officer").seniority, "C-suite")
    check("owner", classify("Owner").seniority, "Owner/Founder")
    check("broker-owner", classify("Broker-Owner").seniority, "Owner/Founder")
    check("leasing agent is Leasing", classify("Leasing Agent").role_type, "Leasing")
    check("IC", classify("Leasing Coordinator").seniority, "IC")
    # Title is better evidence than the source's own vocabulary.
    check("title beats source", classify("Owner", source_seniority="manager").seniority,
          "Owner/Founder")
    check("source fills the gap", classify("", source_seniority="c_suite").seniority, "C-suite")
    # Never emit a value Attio would reject.
    check("junk source discarded", classify("", source_seniority="wizard").seniority, None)
    check("unknown title abstains", classify("Chief Knowledge & Innovation Officer").role_type,
          None)
    # A character-class shortcut for the C-level acronyms over-matches ordinary
    # words. These three all did, at different times.
    for word, want in (("Leasing Coordinator", "IC"), ("Cargo Operations", None),
                       ("Condo Manager", "Manager")):
        check(f"{word!r} is not C-suite", classify(word).seniority, want)
    for acronym in ("CEO", "CFO", "COO", "CMO", "CRO", "CHRO", "CTO"):
        check(f"{acronym} is C-suite", classify(acronym).seniority, "C-suite")


# --------------------------------------------------------------- normalize

@dataclass
class _FakeMapping:
    """Stands in for a source Mapping so the checks can be tested directly."""

    def to_row(self, index: int, raw: dict) -> Row:
        return Row(
            source_index=index, raw=raw, name=raw.get("name"), email=raw.get("email"),
            linkedin=raw.get("linkedin"), company_name=raw.get("company"),
            company_domain=raw.get("domain"),
        )


def test_normalize() -> None:
    m = _FakeMapping()
    kept, dropped = normalize([
        {"name": "A B", "email": "info@acme.com"},                    # role account
        {"name": "C D", "email": "not-an-email"},                     # malformed
        {"name": "E F", "email": "e@acme.com"},                       # ok
        {"name": "E F2", "email": "E@ACME.COM"},                      # in-batch dupe
        {"name": "G H", "email": "g@gmail.com"},                      # free provider
        {"name": "", "email": "", "company": "X", "domain": "x.com"}, # company-only
        {"name": "", "email": "", "company": "", "domain": ""},       # nothing
    ], m)
    reasons = [d.reason for d in dropped]
    check("role account dropped", "role_account" in reasons, True)
    check("malformed dropped", "email_malformed" in reasons, True)
    check("in-batch dupe dropped", "in_batch_duplicate" in reasons, True)
    check("empty row dropped", "no_identifiers" in reasons, True)
    check("kept count", len(kept), 3)

    free = next(r for r in kept if r.email == "g@gmail.com")
    # THE BUG THIS PREVENTS: deriving a company from a personal mailbox would
    # create one Attio account called "gmail.com" with hundreds of employees.
    check("no company from free provider", free.company_domain, None)

    company_only = next(r for r in kept if r.is_company_only)
    check("company-only row survives", company_only.company_domain, "x.com")

    derived = next(r for r in kept if r.email == "e@acme.com")
    check("domain derived from work email", derived.company_domain, "acme.com")


def main() -> int:
    for fn in (test_linkedin, test_email, test_domain, test_name, test_enrich, test_normalize):
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all ingest tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
