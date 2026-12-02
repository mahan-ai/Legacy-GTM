"""
Tests for the ingest pipeline. No network, no dependencies:

    python3 -m tools.ingest.test_ingest

Every case here is a bug that actually shipped and was found by running against
real data rather than by reading the code. They are regression locks, not
coverage theatre — each one was silent: no error, no crash, just quietly wrong
records in the CRM.
"""
from __future__ import annotations

import contextlib
import os
import sys
from dataclasses import dataclass

from .enrich import classify
from .normalize import (
    Row, clean_domain, clean_email, clean_linkedin, clean_person_name,
    company_match_key, linkedin_match_key, linkedin_variants, normalize,
)
# One-way import: test_ledger.py never imports this module, so this isn't a
# cycle. Its TESTS are run from this file's main() too, so the single
# `python3 -m tools.ingest.test_ingest` entry point covers both files.
from .test_ledger import FAILURES as LEDGER_FAILURES, TESTS as LEDGER_TESTS
# Same one-way pattern for account_state.py's own suite (tools/CLAUDE.md:
# one entry point).
from .test_account_state import (
    FAILURES as ACCOUNT_STATE_FAILURES, TESTS as ACCOUNT_STATE_TESTS,
)

# WP6b Unit 2 (preflight.py's new gate checks) lives in its own test file,
# built in parallel by a different unit of this same work package. Guard on
# file existence so an absent file just skips (this unit landing first is
# expected) but a present-and-broken file raises loudly rather than being
# silently skipped.
if os.path.exists(os.path.join(os.path.dirname(__file__), 'test_preflight.py')):
    from .test_preflight import FAILURES as PREFLIGHT_FAILURES, TESTS as PREFLIGHT_TESTS
else:
    PREFLIGHT_TESTS, PREFLIGHT_FAILURES = (), []

from .test_run_isolation import real_runs_snapshot

FAILURES: list[str] = []

# This unit's fixture file — one `clean` reason per row (docs in the test
# that reads it).
LAW_FIXTURE_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "fixtures", "law-fixture.csv")

# WP4's fixture file — 12 rows, one per finder-mapping/slice/screen/queue path.
FINDER_SAMPLE_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "fixtures", "finder_sample.csv")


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

    # THE BUG (2026-10-09): a member id is case-sensitive. Lowercased, LinkedIn,
    # Apify and Unipile all reject it, and 94 of 114 no-email L4/L3 people came
    # back from the presence read unreadable. The id keeps its case; the rest
    # of the canonical form (https, www., no query, no trailing slash) holds.
    member = "https://www.linkedin.com/in/ACwAAAjK4lMBMvlmGNm9V_2PFLQmGXYJFaR21uA"
    check("member id keeps its case", clean_linkedin(member), member)
    check("member id: query and trailing slash still go",
          clean_linkedin(member + "/?miniProfileUrn=urn%3Ali%3Afs"), member)
    check("member id: scheme, host and country folded, id kept",
          clean_linkedin("HTTP://UK.LinkedIn.com/IN/ACoAABcdEfGh/"),
          "https://www.linkedin.com/in/ACoAABcdEfGh")
    check("member id recognised case-insensitively (kept as given)",
          clean_linkedin("linkedin.com/in/acwaaxyz"), "https://www.linkedin.com/in/acwaaxyz")
    check("a public slug still lowercases",
          clean_linkedin("https://www.linkedin.com/in/Jane-Doe-ACwAA1"),
          "https://www.linkedin.com/in/jane-doe-acwaa1")
    check("a company page still lowercases",
          clean_linkedin("https://www.linkedin.com/company/ACwAA-Homes/"),
          "https://www.linkedin.com/company/acwaa-homes")
    check("variants keep the member id's case",
          linkedin_variants(member)[1], "http://www.linkedin.com/in/ACwAAAjK4lMBMvlmGNm9V_2PFLQmGXYJFaR21uA")
    check("match key ignores case", linkedin_match_key(member), member.lower())
    check("match key of nothing", linkedin_match_key("  "), None)

    # One person twice in a file, once with the id's case and once without:
    # still one row (the in-batch dedupe compares case-insensitively).
    kept, dropped = normalize([
        {"name": "Ann Low", "linkedin": member, "company": "Acme", "domain": "acme.com"},
        {"name": "Ann Low", "linkedin": member.lower(), "company": "Acme", "domain": "acme.com"},
    ], _FakeMapping())
    check("member id in two cases: one row kept", [r.linkedin for r in kept], [member])
    check("member id in two cases: the other is an in-batch duplicate",
          [d.reason for d in dropped], ["in_batch_duplicate"])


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


# ------------------------------------------------------------ finder mapping

def test_finder_mapping() -> None:
    """Station 1's `finder` mapping (sources.py), end to end against the real
    14-row fixture — one row per path the finder's CSV can take, plus rows
    13-14 covering the no-approach `slice` a no-demand finder run emits
    (docs/ingest-flow.md, "finder map")."""
    from .enrich import target_level
    from .sources import GENERIC, choose, read_csv

    rows, headers = read_csv(FINDER_SAMPLE_CSV)
    check("finder sample: 14 data rows", len(rows), 14)

    mapping, coverage = choose(headers)
    check("finder sample: chosen mapping is finder", mapping.name, "finder")
    # 14 of FINDER's 18 keys: the persona search (C2, 2026-10-05) added
    # `persona` and `found_via`, which this older sample doesn't carry.
    check("finder sample: coverage >= 0.75", coverage >= 0.75, True)

    # The guard that FINDER's column names stayed literal (snake_case only,
    # no friendly aliases like "Email"): if FINDER ever grew one, GENERIC
    # would start scoring higher on files that happen to use it too. This
    # number is the one the law fixture's own test pins independently
    # (test_ledger_ingest_stations) — checked again here so a regression in
    # either fixture's column names shows up under whichever test runs first.
    _, law_headers = read_csv(LAW_FIXTURE_CSV)
    check("GENERIC still scores 0.62 on law-fixture.csv",
          round(GENERIC.coverage(law_headers), 2), 0.62)

    kept, dropped = normalize(rows, mapping)
    check("finder sample: 14 kept, 0 dropped", (len(kept), len(dropped)), (14, 0))

    by_name = {(r.first_name, r.last_name): r for r in kept}

    row1 = by_name[("Ada", "Morrow")]
    check("row 1: CSV target_level L3 wins over the title regex",
          (row1.target_level, target_level(row1.job_title)), ("L3", "L4"))
    check("row 1: derived email_convention is first.last",
          row1.email_convention, "first.last")

    row4 = by_name[("Dev", "Patel")]
    check("row 4: email_verification Catch-all", row4.email_verification, "Catch-all")
    check("row 4: derived catch_all Yes", row4.catch_all, "Yes")

    row5 = by_name[("Elle", "Fontaine")]
    check("row 5: no email, survives on LinkedIn",
          (row5.email, bool(row5.linkedin)), (None, True))
    check("row 5: bench parses to True", row5.bench, True)

    row12 = by_name[("Liam", "Ashby")]
    check("row 12: no email, survives on LinkedIn",
          (row12.email, bool(row12.linkedin)), (None, True))


def test_enrich_slice() -> None:
    """`enrich.slice_for_row` (called from `enrich_row`) emits the slice a
    row doesn't already carry, reading the approach off `outreach_track`
    same as `schema.slice_for` does (01-crm-schema.md §2) — never a
    hardcoded default — and flags the four ways it can't
    (docs/ingest-flow.md, "Slice — emitted...")."""
    from . import pipeline
    from .enrich import enrich_row
    from .sources import choose, read_csv

    rows, headers = read_csv(FINDER_SAMPLE_CSV)
    mapping, _coverage = choose(headers)
    kept, _dropped = normalize(rows, mapping)
    for row in kept:
        enrich_row(row)
    by_name = {(r.first_name, r.last_name): r for r in kept}

    row1 = by_name[("Ada", "Morrow")]
    check("row 1: CSV slice never recomputed", row1.slice, "Ops/L3/sales")
    check("row 1: no slice flag — the CSV already had one", row1.slice_flag, None)

    row2 = by_name[("Ben", "Ruiz")]
    check("row 2: slice from outreach_track ('Direct Sale' -> sales), "
          "not a hardcoded default", row2.slice, "Leasing/L2/sales")

    row3 = by_name[("Cara", "Noble")]
    check("row 3: L4 slice routes to podcast once outreach_track is known "
          "— the WP2 review's schema.py fix now also applies at ingest time",
          row3.slice, "Ops/L4/podcast")
    check("row 3: no flag — the slice resolved cleanly", row3.slice_flag, None)

    row9 = by_name[("Iris", "Vega")]
    check("row 9: L4, no outreach_track yet -> slice stays unset, never the "
          "broken two-token 'Ops/L4' this pipeline used to write", row9.slice, None)
    check("row 9: flagged slice_no_outreach_track, not slice_approach_pending",
          row9.slice_flag, "enrich:slice_no_outreach_track")

    # Rows 13-14 (2026-09-15 fix): a finder run with no `--demand` file now
    # writes a two-token `function/level` slice — approach genuinely
    # unknown, never a `.../sales` guess. That partial slice must be
    # treated exactly like no slice at all, never passed through as if it
    # were complete.
    row13 = by_name[("Nora", "Vance")]
    check("row 13: a two-token finder slice ('Ops/L1', no approach) is "
          "NOT trusted whole — it never becomes '.../sales'",
          row13.slice, None)
    check("row 13: falls through to the same no-outreach-track flag as a "
          "blank slice, not a new hardcoded default",
          row13.slice_flag, "enrich:slice_no_outreach_track")
    check("row 13: target_level and role_type still land even with no slice",
          (row13.target_level, row13.role_type), ("L1", "Property Management"))

    row14 = by_name[("Owen", "King")]
    check("row 14: a two-token finder slice ('Ops/L4') with outreach_track "
          "now known DERIVES the real slice from outreach_track, not from "
          "the incomplete CSV value", row14.slice, "Ops/L4/mentorship")
    check("row 14: no flag — the derived slice resolved cleanly",
          row14.slice_flag, None)

    no_function = Row(source_index=1000, raw={}, name="No Function", first_name="No",
                      last_name="Function", role_type="Admin / Office", target_level="L2")
    enrich_row(no_function)
    check("role_type outside FUNCTION flags slice_no_function",
          (no_function.slice, no_function.slice_flag),
          (None, "enrich:slice_no_function"))

    no_level = Row(source_index=1001, raw={}, name="No Level", first_name="No",
                  last_name="Level", role_type="Operations", job_title="")
    enrich_row(no_level)
    check("no target_level and a blank title flags slice_no_level",
          (no_level.slice, no_level.slice_flag),
          (None, "enrich:slice_no_level"))

    # "Advisor" is a live outreach_track option with no lane on the
    # Campaigns tab (schema.py's own open issue) — unmapped, not guessed
    # into "mentorship".
    unmapped_track = Row(source_index=1002, raw={}, name="Unmapped Track", first_name="Unmapped",
                         last_name="Track", role_type="Operations", target_level="L3",
                         outreach_track="Advisor")
    enrich_row(unmapped_track)
    check("outreach_track='Advisor' (live but unmapped) flags "
          "slice_unmapped_outreach_track, not guessed",
          (unmapped_track.slice, unmapped_track.slice_flag),
          (None, "enrich:slice_unmapped_outreach_track"))

    # A flag never touches balance() and a row may carry several — proven
    # through the same `ledger_resolved` the real pipeline calls, not a
    # re-implementation of its logic.
    led = pipeline.new_ledger()
    pipeline.ledger_clean(led, len(rows), kept, [], kept)
    pipeline.ledger_resolved(led, kept)
    enrich_stage = led.stage("enrich")
    check("enrich: balances", enrich_stage.balance(), None)
    enrich_flags = {f.reason for f in enrich_stage._flags}
    check("enrich: slice_no_outreach_track flag recorded on the stage",
          "enrich:slice_no_outreach_track" in enrich_flags, True)


def test_bench_decision_no_column() -> None:
    """`write.bench_decision` must not bench a row just because its SOURCE
    never reports `email_verification` at all — only the finder's own CSV
    populates that column (sources.py); AMPLE_LEADS and GENERIC never do.
    Reproduces the exact failure a real reviewer found: running the real
    GENERIC mapping over `fixtures/law-fixture.csv` and feeding every kept
    row through `bench_decision` used to return `(True,
    'no_verified_email')` for all 5 — an Ample Leads / TAM file would queue
    zero people, silently, forever."""
    from .sources import choose, read_csv
    from .write import bench_decision

    rows, headers = read_csv(LAW_FIXTURE_CSV)
    mapping, _coverage = choose(headers)
    check("law fixture still maps as GENERIC (no email_verification column)",
          mapping.name, "generic")
    kept, _dropped = normalize(rows, mapping)
    check("law fixture: 5 real rows, none carrying email_verification",
          (len(kept), any(r.email_verification for r in kept)), (5, False))

    decisions = [bench_decision(r) for r in kept]
    with_email = [d for r, d in zip(kept, decisions) if r.email]
    without_email = [d for r, d in zip(kept, decisions) if not r.email]
    check("every kept row with an email is NOT benched "
          "(missing email_verification means 'not told', not 'known bad')",
          all(bench is False for bench, _why in with_email), True)
    check("a kept row with no email at all is still benched",
          all(bench is True and why == "no_verified_email"
              for bench, why in without_email) if without_email else True,
          True)

    # The finder's own three non-sendable verification states still bench,
    # explicit-bad beats "not told."
    for bad in ("Risky", "Invalid", "Unknown"):
        row = _law_row(9000, email="bad@x.example", email_verification=bad)
        check(f"finder-reported '{bad}' still benches",
              bench_decision(row), (True, "no_verified_email"))

    # Catch-all is sendable, same as Verified — decisions.md, "Catch-all
    # domains: Send, capped at one per account per cycle, tracked as their
    # own state." Benching it was the second half of the same bug.
    catch_all_row = _law_row(9001, email="ca@x.example", email_verification="Catch-all")
    check("finder-reported 'Catch-all' is NOT benched",
          bench_decision(catch_all_row), (False, ""))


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


def test_normalize_not_a_person() -> None:
    """Bug sweep 2026-10-09 #11: a finder row whose name is a placeholder,
    two people, or a company / property page stops `clean:not_a_person`.
    Real names, initials included, are kept; other sources are untouched."""
    from .sources import FINDER

    names = [("John", "Doe"), ("Jane", "Smith"), ("Test", "User"), ("Brittney", "undefined"),
             ("Michael", "Fogarty and Sandra Wilkinson"), ("Bob", "& Sue Lee"),
             ("Creekside", "Apartments"), ("Leasing", "Parkside"),
             ("Triumph", "Property Management"), ("Peace", "Properties Builders"),
             ("Savoy", "Properties"), ("The", "BradfordLP"), ("Circle", "Point Homes"),
             # kept: real people, initials and common names included
             ("John", "Smith"), ("AJ", "Smith"), ("WL", "Bill Sisson"), ("Alexander", "Anderson")]
    raw = [{"first_name": f, "last_name": l, "company_domain": f"c{i}.example.com",
            "linkedin": "", "found_via": "website"} for i, (f, l) in enumerate(names)]
    kept, dropped = normalize(raw, FINDER.bind(list(raw[0].keys())))
    check("not_a_person: the thirteen non-people drop",
          sorted((d.source_index, d.reason) for d in dropped),
          [(i, "not_a_person") for i in range(13)])
    check("not_a_person: real people kept", [r.name for r in kept],
          ["John Smith", "AJ Smith", "WL Bill Sisson", "Alexander Anderson"])
    other, other_dropped = normalize(
        [{"name": "Creekside Apartments", "email": "c@creekside.com"}], _FakeMapping())
    check("not_a_person: finder rows only", (len(other), other_dropped), (1, []))


# ---------------------------------------------------------------- dispatch

def test_dispatch_assign() -> None:
    from .dispatch import assign, use_case_token

    # THE RULE: the campaign name's last token is the use case, and a person
    # never re-enters a use case their enrollment history already shows.
    check("token from convention name",
          use_case_token("Ops/l3/ops-leader/11-250/triage-escalation"),
          "triage-escalation")
    # Close-era names have no slash — history from before the convention must
    # not block anything, or nobody contacted pre-migration is routable.
    check("legacy name yields no token", use_case_token("PM list all in one"), None)
    check("pre-rename podcast name maps to the tab's use case",
          use_case_token("PM/2026-09/podcast-invite"), "podcast")
    check("pre-rename advisor name maps to mentorship",
          use_case_token("PM/2026-09/advisor-invite"), "mentorship")
    check("pre-rename dom-owner-report maps to owner-report",
          use_case_token("Leasing/l2/manager/11-250/dom-owner-report"), "owner-report")
    check("empty name yields no token", use_case_token(None), None)

    a = ("cid-a", "speed-to-lead")
    b = ("cid-b", "dom-owner-report")

    # Even split: four clean people over two campaigns land 2/2.
    picks = assign([set(), set(), set(), set()], [a, b])
    check("even split", sorted([picks.count("cid-a"), picks.count("cid-b")]), [2, 2])

    # Re-touch: someone who has been through speed-to-lead only gets b...
    check("tried use case avoided", assign([{"speed-to-lead"}], [a, b]), ["cid-b"])
    # ...and someone who has been through both is exhausted, not re-sent.
    check("exhausted is None", assign([{"speed-to-lead", "dom-owner-report"}], [a, b]), [None])

    # Balance survives the rule: two people barred from A must not pile onto B
    # while clean people also default there. Least-loaded pick keeps it even.
    picks = assign([{"speed-to-lead"}, {"speed-to-lead"}, set(), set()], [a, b])
    check("barred people don't skew the split",
          sorted([picks.count("cid-a"), picks.count("cid-b")]), [2, 2])


def test_variables_and_segments() -> None:
    from .dispatch import normalize_routing
    from .segment import flatten, key_and_facts

    person = {"values": {
        "name": [{"full_name": "Dana Whitfield", "first_name": "Dana"}],
        "seniority": [{"option": {"title": "C-suite"}}],
        "role_type": [{"option": {"title": "Operations"}}],
        "job_title": [{"value": "Director of Operations"}],
        "record_id": [{"value": "should-never-be-a-variable"}],
        "last_email_interaction": [{"value": "2026-08-01"}],
    }}
    company = {"values": {
        "name": [{"value": "Radius Properties"}],
        "employee_range": [{"option": {"title": "11-50"}}],
        "niche": [{"option": {"title": "Property Management"}},
                  {"option": {"title": "Real Estate Brokerage"}}],
        "primary_location": [{"locality": "New York"}],
        "leasing_response_days": [],          # the fact nobody has gathered yet
    }}

    v = flatten(person, company)
    # Person bare, company prefixed — `name` exists on both, and a silent
    # collision would put the company's name in a greeting.
    check("person attr bare", v.get("job_title"), "Director of Operations")
    check("company attr prefixed", v.get("company_name"), "Radius Properties")
    check("person name still separate", v.get("name"), "Dana Whitfield")
    # Instantly rejects arrays; a multi-select has to arrive as a scalar.
    check("multi-select joined", v.get("company_niche"),
          "Property Management, Real Estate Brokerage")
    # An EMPTY variable renders a hole in a sentence. Absent is a routing
    # decision; blank is a broken email. Never send blank.
    check("empty attr absent", "company_leasing_response_days" in v, False)
    check("bookkeeping skipped", "record_id" in v, False)
    check("interaction skipped", "last_email_interaction" in v, False)
    # The copy writes {{location}}; Attio slugs it `primary_location`. The
    # alias is emitted BESIDE the slug, never instead of it — renaming one
    # would break every campaign already referencing the other.
    check("location alias emitted", v.get("location"), "New York")
    check("the Attio slug stays", v.get("company_primary_location"), "New York")

    # THE BUG: in a dry run a brand-new person has no Attio record, so reading
    # seniority off `None` reported the whole file as no-seniority/no-role —
    # the segment preview went blank exactly when the list was new.
    class Row:
        seniority, role_type = "C-suite", "Operations"
    blank_key, _ = key_and_facts(None, company)
    check("dry run without the row is blank",
          blank_key.endswith("no-seniority / no-role / no-track"), True)
    row_key, facts = key_and_facts(None, company, Row())
    check("row rescues the dry-run segment",
          row_key, "Property Management+Real Estate Brokerage / no-sub / 11-50 / C-suite / Operations / no-track")
    check("employee_range is in the key", "11-50" in row_key, True)
    check("facts carry the tier key", "account_tier" in facts, True)

    # Both routing shapes the agent may send.
    check("plain list still works",
          normalize_routing({"s": ["a", "b"]}), {"s": {"campaigns": ["a", "b"], "require": []}})
    check("require carried through",
          normalize_routing({"s": {"campaigns": ["a"], "require": ["company_city"]}}),
          {"s": {"campaigns": ["a"], "require": ["company_city"]}})


def test_events() -> None:
    """Event ingress, with a fake Attio so no network is needed.

    WP6b gave `handle_instantly` a `stage, rid` pair (the ledgering —
    context/process/e2e-tests.md) ahead of `payload`, and `events.py` now
    owns a much larger fixture of its own (`events.selftest`, run from this
    file's `main()`) covering the ledger, the cooldown, the Engaged freeze,
    task/Slack safety, and the retired `heyreach` source stopping
    `events:unknown_source`. This function keeps its original job — the
    pre-WP6b regression locks for bounce/unsubscribe/completed/counters/
    unknown-person/case-normalization — routed through the public `handle()`
    entry point instead of calling the provider handler directly, so it
    exercises the real ledgered path rather than a signature this file
    would otherwise have to fake. LinkedIn activity never arrives through
    events.py: it reaches Attio through the LinkedIn engine's own mirror
    (tools/linkedin/convex/attio.ts)."""
    from .events import EventSink, handle, _dig

    def handle_instantly(sink_unused, payload):
        return handle("instantly", payload, sink_unused.attio)

    class FakeAttio:
        """Records writes instead of making them."""
        def __init__(self, person, enrollment):
            self._person, self._enrollment = person, enrollment
            self.writes, self.created = [], []
        def resolve_by(self, obj, attr, value): return self._person
        def query(self, obj, filter=None, limit=500):
            return [self._enrollment] if self._enrollment else []
        def merge(self, obj, rid, values): self.writes.append((obj, values))
        def create(self, obj, values):
            self.created.append((obj, values))
            return {"data": {"id": {"record_id": "act-1"}, "values": {}}}
        @staticmethod
        def value(rec, slug): return Attio_value(rec, slug)

    def Attio_value(record, slug):
        entries = (record.get("values") or {}).get(slug) or []
        if not entries: return None
        e = entries[0]
        return e.get("value") or (e.get("option") or {}).get("title") or e.get("full_name")

    def person(**vals):
        return {"id": {"record_id": "p-1"},
                "values": {k: [{"value": v}] for k, v in vals.items()}}
    def enrollment(outcome="Active", **vals):
        v = {"outcome": [{"option": {"title": outcome}}]}
        v.update({k: [{"value": x}] for k, x in vals.items()})
        return {"id": {"record_id": "e-1"}, "values": v}

    # Payload shapes differ between provider versions; every read lists them.
    check("_dig finds nested", _dig({"lead": {"email": "a@b.c"}}, "lead_email", "lead.email"), "a@b.c")
    check("_dig skips empties", _dig({"a": "", "b": "x"}, "a", "b"), "x")

    # THE BUG THIS PREVENTS: treating a bounce as a human decision. A dead
    # address must block the EMAIL CHANNEL only — 150 people in this CRM have
    # a bounced address and a live LinkedIn, and blocking the person loses them.
    fake = FakeAttio(person(), enrollment())
    r = handle_instantly(EventSink(fake), {"event_type": "email_bounced", "lead_email": "a@b.c"})
    check("bounce marks the address invalid", r["person_values"]["email_verification"], "Invalid")
    check("bounce never blocks the person", "do_not_contact" in r["person_values"], False)

    # An unsubscribe IS a human decision — the one event that blocks a person.
    fake = FakeAttio(person(), enrollment())
    r = handle_instantly(EventSink(fake), {"event_type": "lead_unsubscribed", "lead_email": "a@b.c"})
    check("unsubscribe blocks the person", r["person_values"]["do_not_contact"], True)

    # THE 10,118 BUG: nothing was subscribed to campaign_completed, so every
    # enrollment stayed Active forever and screening lost its only real signal.
    fake = FakeAttio(person(), enrollment("Active"))
    r = handle_instantly(EventSink(fake), {"event_type": "campaign_completed", "lead_email": "a@b.c"})
    check("completed closes an Active enrollment",
          r["enrollment_values"]["outcome"], "Completed - no reply")
    # ...but never reopens or overwrites one that already ended.
    fake = FakeAttio(person(), enrollment("Replied - positive"))
    r = handle_instantly(EventSink(fake), {"event_type": "campaign_completed", "lead_email": "a@b.c"})
    check("completed leaves a finished enrollment alone", r["enrollment_values"], {})

    # Counters are read-then-write so a retried webhook can't double-count.
    fake = FakeAttio(person(), enrollment(emails_sent=3))
    r = handle_instantly(EventSink(fake), {"event_type": "email_sent", "lead_email": "a@b.c"})
    check("emails_sent increments from stored", r["enrollment_values"]["emails_sent"], 4)

    # An event for someone we never staged is a signal, not a record to invent.
    fake = FakeAttio(None, None)
    r = handle_instantly(EventSink(fake), {"event_type": "reply_received", "lead_email": "x@y.z"})
    check("unknown person is reported", r["unknown_person"], "x@y.z")
    check("unknown person writes nothing", fake.writes, [])

    # Unrecognised events are ignored, never guessed at.
    fake = FakeAttio(person(), enrollment())
    check("unknown event ignored",
          handle_instantly(EventSink(fake), {"event_type": "email_opened"})["ignored"],
          "email_opened")

    # Registered UPPERCASE, documented lowercase. Both must work or every
    # event silently falls through as unrecognised.
    fake = FakeAttio(person(), enrollment("Active"))
    r = handle_instantly(EventSink(fake), {"event_type": "EMAIL_BOUNCED", "lead_email": "a@b.c"})
    check("uppercase instantly event handled",
          r["person_values"]["email_verification"], "Invalid")




def test_icp_gate():
    from .qualify import qualify

    def rec(**vals):
        values = {}
        for slug, v in vals.items():
            if isinstance(v, list):
                values[slug] = [{"option": {"title": t}} for t in v]
            else:
                values[slug] = [{"option": {"title": v}}]
        return {"id": {"record_id": "x"}, "values": values}

    icp = {"niche": "Property Management", "size_bands": ["11-50", "51-250"],
           "size_blank": "pass_flagged", "require_target_level": True}

    good_co = rec(niche=["Property Management"], employee_range="11-50")
    good_p = rec(target_level="L4")
    fails, flags = qualify(good_co, good_p, icp)
    check("icp: good pair passes", (fails, flags), ([], []))

    solar = rec(niche=["Solar"], employee_range="11-50")
    fails, _ = qualify(solar, good_p, icp)
    check("icp: wrong niche fails", bool(fails), True)

    big = rec(niche=["Property Management"], employee_range="1-10")
    fails, _ = qualify(big, good_p, icp)
    check("icp: out-of-band size fails", fails, ["icp: size 1-10 out of band"])

    blank = rec(niche=["Property Management"])
    fails, flags = qualify(blank, good_p, icp)
    check("icp: blank size passes flagged", (fails, flags),
          ([], ["icp: size unknown"]))

    # The one size rule (size_rule.size_band, Luka 2026-10-21, Rule 10):
    # In ICP is in size below 251-1K whatever the vendor says; unverified
    # accounts still need a size_bands range.
    fails, flags = qualify(rec(niche=["Property Management"], employee_range="1-10",
                               icp_status="In ICP"), good_p, icp)
    check("icp: In ICP + 1-10 passes (Rule 10)", (fails, flags), ([], []))
    fails, flags = qualify(rec(niche=["Property Management"], icp_status="In ICP"), good_p, icp)
    check("icp: In ICP + blank size passes, no size flag", (fails, flags), ([], []))
    fails, _ = qualify(rec(niche=["Property Management"], employee_range="251-1K",
                           icp_status="In ICP"), good_p, icp)
    check("icp: In ICP + 251-1K fails", fails, ["icp: size 251-1K out of band"])
    fails, _ = qualify(rec(niche=["Property Management"], employee_range="1-10",
                           icp_status="Unclassified"), good_p, icp)
    check("icp: unverified (Unclassified) + 1-10 fails", fails, ["icp: size 1-10 out of band"])

    # gate:niche_unknown — a company on the record with no niche at all yet
    # (AI classification pending) flags rather than fails.
    no_niche = rec(employee_range="11-50")
    fails, flags = qualify(no_niche, good_p, icp)
    check("icp: blank niche passes flagged", (fails, flags),
          ([], ["icp: niche unknown"]))

    fails, flags = qualify(None, good_p, icp)
    check("icp: new company passes flagged", (fails, ["icp: new company, facts pending"]),
          ([], flags))

    no_level = rec(niche=["Property Management"], employee_range="51-250")
    fails, flags = qualify(no_level, rec(), icp)
    check("icp: missing level flags, never blocks", (fails, flags),
          ([], ["icp: target level unknown"]))

    # gate:target_level_unknown also reads the in-flight Row's target_level
    # when the person hasn't been written yet (a dry run before Station 5) —
    # not just the Attio value.
    @dataclass
    class _RowStub:
        target_level: str | None = None

    fails, flags = qualify(no_level, None, icp, row=_RowStub(target_level="L3"))
    check("icp: row-carried target_level satisfies the gate, no flag",
          (fails, flags), ([], []))
    fails, flags = qualify(no_level, None, icp, row=_RowStub(target_level=None))
    check("icp: neither person nor row has a level -> flagged",
          (fails, flags), ([], ["icp: target level unknown"]))


# --------------------------------------------------------------- preflight

_EM = "\u2014"
_ACCOUNTS = {"a@send.com": {"email": "a@send.com", "first_name": "Luka", "last_name": "Eric"},
             "b@send.com": {"email": "b@send.com", "first_name": "Filip", "last_name": "Kovac"}}
_ICP = {"niche": "Property Management", "size_bands": ["11-50", "51-250"],
        "size_blank": "pass_flagged", "require_target_level": True}


def _campaign(**overrides) -> dict:
    """A clean Instantly campaign object, fresh each call so a case can mutate it."""
    c = {"id": "cid-a", "name": "Podcast/l4/owner/11-250/podcast-invite", "status": 1,
         "bcc_list": ["luka+crm@riverwelldata.com"], "email_list": ["a@send.com", "b@send.com"],
         "sequences": [{"steps": [
             {"type": "email", "delay": 3, "delay_unit": "days",
              "variants": [{"subject": "hi {{firstName}}", "body": "{{outreach_hook}} ..."}]},
             {"delay": 5, "delay_unit": "days", "variants": [{"subject": "re", "body": "..."}]},
             {"delay": 0, "delay_unit": "days", "variants": [{"subject": "re", "body": "..."}]},
         ]}]}
    c.update(overrides)
    return c


def _li_campaign(cid: str, name: str, *, status: str = "active",
                 senders=("seat-1",), uses_hook: bool = True,
                 steps: int = 2):
    """A clean `provider.Campaign` for a LinkedIn fixture (WPL2,
    2026-09-16) — a real `Campaign` dataclass, not a raw dict, matching
    what `UnipileProvider.campaign()` actually returns (`preflight.
    _as_campaign` passes a `Campaign` instance straight through). Two
    steps by default (a connection request, no hook, then a message that
    references `{{outreach_hook}}` — the `{{token}}` syntax of the LinkedIn
    engine's copy doc, rendered by `render_linkedin`) so
    `preflight:sequence_missing` never fires unless a case asks for
    `steps=1`; `uses_hook=False` drops the hook reference from the second
    step for a case that wants a hookless LinkedIn campaign instead. The
    default `senders=("seat-1",)` matches `_FakeUnipile`'s default healthy
    seat ("Seat One"), so the render gate always has a sender first name."""
    from .provider import Campaign, Step, Variant
    message_body = "{{outreach_hook}}" if uses_hook else "just checking in"
    step_list = [Step(delay_after_days=0, variants=(Variant(subject="", body="connect"),))]
    if steps > 1:
        step_list.append(Step(delay_after_days=3,
                              variants=(Variant(subject="", body=message_body),)))
    for _ in range(steps - len(step_list)):
        step_list.append(Step(delay_after_days=3, variants=(Variant(subject="", body="..."),)))
    return Campaign(id=cid, name=name, status=status, steps=tuple(step_list),
                    senders=tuple(senders), bcc=(), text_only=True)


def _person(rid, first, last, email, *, verified="Verified", company=None,
            hook="saw your talk", level="L4", seniority="Owner/Founder",
            hook_status="approved", bench=None, verification_active_from=None,
            slice=None, linkedin=None, do_not_contact=None, location=None) -> dict:
    """`hook_status` defaults to `"approved"` (WP6b, 2026-09-15): every
    fixture built before `gate:hook_not_approved` existed already meant "this
    lead's hook is fine to send" whenever it set a `hook`, and `judge_batch`/
    `check_leads` now always carry a `Gates` (never None) so that new check
    is live on every path through here — leaving the default unset would
    silently flip dozens of pre-existing "this lead should pass" fixtures
    into new failures that have nothing to do with what they're testing.
    Pass `hook_status=None` (or "draft"/"rejected"/"none") to exercise the
    gate itself. `bench` defaults to unset (no field at all) so
    `verification_age_days`/the stale-verification gate stay untouched
    unless a fixture explicitly opts in. `location=(region, country_code)`
    writes the raw `primary_location` entry `preflight._recipient_state_
    country` reads for the LinkedIn timezone gate (a LinkedIn fixture
    passes a US state so the gate resolves a real zone, never the flagged
    default)."""
    values = {
        "name": [{"first_name": first, "last_name": last,
                  "full_name": f"{first} {last}".strip()}],
        "seniority": [{"option": {"title": seniority}}],
        "role_type": [{"option": {"title": "Property Management"}}],
    }
    if email:
        values["email_addresses"] = [{"email_address": email}]
    if verified:
        entry = {"option": {"title": verified}}
        if verification_active_from:
            entry["active_from"] = verification_active_from
        values["email_verification"] = [entry]
    if company:
        values["company"] = [{"target_object": "companies", "target_record_id": company}]
    if hook:
        values["outreach_hook"] = [{"value": hook}]
        if hook_status:
            values["hook_status"] = [{"option": {"title": hook_status}}]
    if level:
        values["target_level"] = [{"option": {"title": level}}]
    if bench is not None:
        values["bench"] = [{"value": bench}]
    if slice is not None:
        values["slice"] = [{"value": slice}]
    if linkedin is not None:
        values["linkedin"] = [{"value": linkedin}]
    if do_not_contact is not None:
        values["do_not_contact"] = [{"value": do_not_contact}]
    if location is not None:
        region, country_code = location
        loc_entry: dict = {}
        if region:
            loc_entry["region"] = region
        if country_code:
            loc_entry["country_code"] = country_code
        values["primary_location"] = [loc_entry]
    return {"id": {"record_id": rid}, "values": values}


def _company(rid, name="Radius Properties", *, size="11-50", niche="Property Management",
            account_status=None, sweep_state=None, associated_deals=False) -> dict:
    values = {"name": [{"value": name}]}
    if niche:
        values["niche"] = [{"option": {"title": niche}}]
    if size:
        values["employee_range"] = [{"option": {"title": size}}]
    if account_status:
        values["account_status"] = [{"option": {"title": account_status}}]
    if sweep_state:
        values["sweep_state"] = [{"option": {"title": sweep_state}}]
    if associated_deals:
        values["associated_deals"] = [{"target_record_id": "deal-account"}]
    return {"id": {"record_id": rid}, "values": values}


def test_preflight_campaign() -> None:
    from .preflight import (copy_texts, copy_variables, delays_ok, judge_campaign,
                            real_first_name, report)
    reasons: list[str] = []      # every string emitted, checked for em dashes at the end

    # THE BUG: [0, 3, 5] read as "wait before" sent steps 1 and 2 twenty
    # minutes apart on 2026-09-07. Delay is the wait AFTER the step.
    for delays, want in (([3, 5, 0], True), ([0, 3, 5], False), ([3, 5, 5], False),
                         ([0], True), ([3], False), ([], False), ([3, 0, 0], False),
                         ([1, 1, 0], True)):
        check(f"delays_ok {delays}", delays_ok(delays), want)

    # "Mitch Walters," opened a real email because the full name sat in first_name.
    for first, want in (("Mitch", True), ("Mitch Walters", False), ("Mitch Walters,", False),
                        ("Mitch,", False), ("", False), (None, False), ("  Mitch ", True),
                        ("Mary-Jane", True), ("O'Neil", True), ("J.R.", True),
                        ("undefined", False), ("null", False), ("None", False)):
        check(f"real_first_name {first!r}", real_first_name(first), want)
    # Bug sweep 2026-10-09 #11: "Hi WL," went out to WL Bill Sisson; a nickname
    # with no second given name stays; a non-person full name is held.
    for first, full, want in (("WL", "WL Bill Sisson", False), ("AJ", "AJ Smith", True),
                              ("TJ", None, True), ("Bill", "WL Bill Sisson", True),
                              ("John", "John Doe", False), ("Circle", "Circle Point Homes", False),
                              ("Michael", "Michael Fogarty and Sandra Wilkinson", False),
                              ("Brittney", "Brittney undefined", False)):
        check(f"real_first_name {first!r} of {full!r}", real_first_name(first, full), want)

    c = _campaign()
    c["sequences"][0]["steps"][0]["variants"] = [
        {"subject": "{{ firstName }}", "body": "{{outreach_hook}} and {{company_name|there}}"},
        {"subject": "{{secret}}", "body": "", "v_disabled": True}]
    check("copy_variables", copy_variables(c), {"firstName", "outreach_hook", "company_name"})
    numbered = [(s, v, k) for s, v, k, _ in copy_texts(c)]
    check("copy_texts numbers from 1", numbered[:2], [(1, 1, "subject"), (1, 1, "body")])
    check("copy_texts skips disabled", (1, 2, "subject") in numbered, False)
    check("copy_texts step 2", (2, 1, "subject") in numbered, True)

    def judge(campaign, accounts=_ACCOUNTS):
        j = judge_campaign("cid-a", campaign, accounts)
        reasons.extend(j["failures"] + j["flags"])
        return j

    j = judge(_campaign())
    check("clean ok", (j["ok"], j["failures"]), (True, []))
    check("clean checks", all(j["checks"].values()), True)
    check("clean facts", (j["token"], j["uses_hook"], j["delays"], j["senders"]),
          ("podcast", True, [3, 5, 0], 2))

    j = judge(_campaign(status=0))
    check("draft is ok, flagged for activation",
          (j["ok"], j["checks"]["status"], "preflight:draft_needs_activation" in j["flags"]),
          (True, True, True))
    check("completed fails", judge(_campaign(status=3))["ok"], False)
    check("no status fails", judge(_campaign(status=None))["ok"], False)

    c = _campaign()
    for step, d in zip(c["sequences"][0]["steps"], [0, 3, 5]):
        step["delay"] = d
    j = judge(c)
    check("[0,3,5] fails", (any("[0, 3, 5]" in f for f in j["failures"]), j["checks"]["delays"]),
          (True, False))
    c = _campaign()
    c["sequences"][0]["steps"][0]["delay_unit"] = "hours"
    j = judge(c)
    check("hours flags only", (j["ok"], any("hours" in f for f in j["flags"])), (True, True))

    j = judge(_campaign(bcc_list=[]))
    check("no bcc fails", (j["ok"], j["has_bcc"], j["checks"]["bcc"]), (False, False, False))
    check("legacy bcc key ignored", judge(_campaign(bcc=None))["ok"], True)

    check("no senders fails", judge(_campaign(email_list=[]))["ok"], False)
    j = judge(_campaign(email_list=["a@send.com", "ghost@send.com"]))
    check("unknown sender named", any("ghost@send.com" in f for f in j["failures"]), True)
    nameless = {**_ACCOUNTS, "b@send.com": {"email": "b@send.com", "first_name": "", "last_name": "K"}}
    check("nameless sender fails", judge(_campaign(), nameless)["ok"], False)
    j = judge(_campaign(), None)
    check("accounts unavailable flags only", (j["ok"], len(j["flags"])), (True, 1))

    c = _campaign()
    c["sequences"][0]["steps"][0]["variants"][0]["subject"] = ""
    check("empty step-1 subject", judge(c)["failures"], ["step 1 variant 1 has an empty subject"])
    c = _campaign()
    c["sequences"][0]["steps"][1]["variants"][0]["subject"] = ""
    check("empty step-2 subject allowed", judge(c)["ok"], True)
    c = _campaign()
    c["sequences"][0]["steps"][1]["variants"][0]["body"] = "hi " + _EM + " there"
    check("em dash in step 2 body", any("step 2" in f for f in judge(c)["failures"]), True)
    c = _campaign()
    c["sequences"][0]["steps"][1]["variants"].append({"subject": "x", "body": _EM, "v_disabled": True})
    check("em dash in disabled variant ignored", judge(c)["ok"], True)

    j = judge(None)
    check("missing campaign", (j["exists"], j["failures"]),
          (False, ["campaign not found in Instantly"]))

    check("reasons collected", len(reasons) > 10, True)
    check("no em dash in campaign reasons", [r for r in reasons if _EM in r], [])

    clean = judge_campaign("cid-a", _campaign(), _ACCOUNTS)
    broken = judge_campaign("cid-b", _campaign(status=3), _ACCOUNTS)
    no_leads = {"checked": 1, "failures": [], "flags": [], "membership_checked": True}
    bad_leads = {**no_leads, "failures": [{"code": "x"}]}
    check("report ok", report({"cid-a": clean}, no_leads)["ok"], True)
    check("report campaign failure", report({"cid-a": clean, "cid-b": broken}, no_leads)["ok"], False)
    check("report lead failure", report({"cid-a": clean}, bad_leads)["ok"], False)
    r = report({"cid-a": clean}, None)
    check("report without leads", ("skipped" in r["leads"], r["leads"]["failures"], r["ok"]),
          (True, [], True))
    check("report without leads still fails on campaign",
          report({"cid-b": broken}, None)["ok"], False)


def test_preflight_leads() -> None:
    from .preflight import Lead, judge_batch, judge_lead
    reasons: list[str] = []
    radius = _company("c-1")

    def lead(rid="p-1", first="Dana", last="Whitfield", email="dana@radius.com",
             company=radius, needs_hook=False, **kw):
        cid = company["id"]["record_id"] if company else None
        return Lead(person=_person(rid, first, last, email, company=cid, **kw),
                    company=company, needs_hook=needs_hook)

    def judge(l, in_campaigns=()):
        f, fl = judge_lead(l, icp=_ICP, in_campaigns=set(in_campaigns))
        reasons.extend(r for _, r in f + fl)
        return f, fl

    check("clean lead", judge(lead()), ([], []))
    f, _ = judge(lead(verified="Risky"))
    check("risky email", [(c, "Risky" in r) for c, r in f], [("email", True)])
    f, _ = judge(lead(email=None))
    check("no email", f, [("email", "no email address")])
    f, _ = judge(lead(first="Mitch Walters"))
    check("full name in first_name", [c for c, _ in f], ["first_name"])
    f, _ = judge(lead(), {"cid-x"})
    check("in campaign", [(c, "cid-x" in r) for c, r in f], [("in_campaign", True)])
    # The ICP rule is qualify's, reused: its strings arrive verbatim.
    f, _ = judge(lead(company=_company("c-2", size="1-10")))
    check("icp size", f, [("icp", "icp: size 1-10 out of band")])
    f, fl = judge(lead(company=_company("c-2", size=None)))
    check("icp blank size flags", (f, fl), ([], [("icp", "icp: size unknown")]))
    f, _ = judge(lead(company=_company("c-2", niche="Solar")))
    check("icp niche", [c for c, _ in f], ["icp"])
    f, fl = judge(lead(company=None))
    check("no company flags only", (f, [c for c, _ in fl]), ([], ["icp"]))
    f, _ = judge(lead(hook=None, needs_hook=True))
    check("hook needed and missing", [c for c, _ in f], ["hook"])
    check("hook needed and present", judge(lead(needs_hook=True)), ([], []))
    check("hook not needed", judge(lead(hook=None)), ([], []))

    # The old one-person-per-company slot is now the account-cap rule
    # (2026-09-15): up to `account_state.ACCOUNT_CAP` (4) people per company
    # per run, and a collision only when two people share a `slice` — a
    # blank slice never collides with anything, including another blank
    # one. Neither `a` nor `b` below carries a slice, so both now pass; the
    # cap-exceeded and same-slice-collision cases have their own dedicated
    # matrix in test_preflight.py's `test_judge_batch_account_cap_and_
    # slice_collision`.
    a = lead("p-a", email="a@radius.com")
    b = lead("p-b", first="Eli", email="b@radius.com")
    v = judge_batch([a, b], icp=_ICP, membership={})
    check("two people, no slice, one company: both fit under the account cap",
          v["failures"], [])
    three = [lead(f"p-{i}", email=f"{i}@x.com", company=_company(f"c-{i}")) for i in range(3)]
    check("three companies pass", judge_batch(three, icp=_ICP, membership={})["failures"], [])
    loose = [lead("p-1", email="1@x.com", company=None), lead("p-2", email="2@x.com", company=None)]
    check("no company never grouped",
          [f for f in judge_batch(loose, icp=_ICP, membership={})["failures"]], [])
    # A held first person must not count against the company's cap: only the
    # leads that actually pass claim a slot.
    v = judge_batch([lead("p-h", first="Mitch Walters", email="h@radius.com"), a],
                    icp=_ICP, membership={})
    check("held first does not block second",
          [(f["record_id"], f["code"]) for f in v["failures"]], [("p-h", "first_name")])
    # Same for a lead the caller already knows will not go (`blocked`): it
    # passes every check here, but never claims a company slot.
    blocked = lead("p-x", first="Xena", email="x@radius.com")
    blocked.blocked = "missing_variables"
    v = judge_batch([blocked, a, b], icp=_ICP, membership={})
    check("blocked first claims no slot; a and b both still fit under the cap",
          v["failures"], [])

    # One rule for "verified email": dispatch._email_ok decides who is
    # routable at all, and the judge must never disagree with it.
    from .attio import Attio
    from .dispatch import _email_ok
    for l in (lead(), lead(verified="Risky"), lead(verified=None), lead(email=None)):
        f, _ = judge_lead(l, icp=_ICP, in_campaigns=set())
        check(f"email rule agrees with _email_ok "
              f"({l.email}, {Attio.value(l.person, 'email_verification')})",
              "email" in [c for c, _ in f], not _email_ok(l.person))

    v = judge_batch([lead()], icp=_ICP, membership=None)
    check("membership not fetched",
          (v["membership_checked"], [f for f in v["failures"] if f["code"] == "in_campaign"]),
          (False, []))
    v = judge_batch([lead()], icp=_ICP, membership={"dana@radius.com": {"cid-1"}})
    check("membership hit", (v["membership_checked"], [f["code"] for f in v["failures"]]),
          (True, ["in_campaign"]))
    v = judge_batch([lead(first="Mitch Walters", company=_company("c-9", size=None))],
                    icp=_ICP, membership={})
    for entry in v["failures"] + v["flags"]:
        check("entry keys", sorted(entry), ["code", "email", "reason", "record_id"])
    check("checked counts leads", v["checked"], 1)
    reasons.extend(e["reason"] for e in v["failures"] + v["flags"])
    check("no em dash in lead reasons", [r for r in reasons if _EM in r], [])


def test_instantly_client() -> None:
    from .dispatch import Instantly

    inst = Instantly(api_key="k", dry_run=True)
    calls: list = []
    cursor = "2026-07-22T13:25:51.309Z&x@y.com"
    pages = [{"items": [{"email": "A@Send.com"}], "next_starting_after": cursor},
             {"items": [{"email": "b@send.com"}], "next_starting_after": cursor}]

    def fake(method, path, body=None):
        calls.append((method, path, body))
        return pages[min(len(calls) - 1, len(pages) - 1)]
    inst._request = fake
    out = inst.accounts()
    # The cursor carries '&' and '@': unquoted, the query string splits on it.
    check("accounts quotes the cursor",
          "starting_after=2026-07-22T13%3A25%3A51.309Z%26x%40y.com" in calls[1][1], True)
    check("accounts stops on a repeated cursor", len(calls), 2)
    check("accounts keys lowercased", sorted(out), ["a@send.com", "b@send.com"])
    calls.clear()
    pages[:] = [{"items": [{"email": "a@send.com"}]}]
    inst.accounts()
    check("accounts stops without a cursor", len(calls), 1)
    inst.api_key = None
    calls.clear()
    check("accounts without a key", (inst.accounts(), calls), ({}, []))

    inst = Instantly(api_key="k", dry_run=True)
    calls = []

    def empty(method, path, body=None):
        calls.append((method, path, body))
        return {"items": []}
    inst._request = empty
    inst.leads_by_email([f"User{i}@X.com" for i in range(250)])
    check("leads_by_email chunks of 100", [len(b["contacts"]) for _, _, b in calls], [100, 100, 50])
    check("leads_by_email path", {(m, p) for m, p, _ in calls}, {("POST", "/leads/list")})
    check("leads_by_email lowercases",
          all(c == c.lower() for _, _, b in calls for c in b["contacts"]), True)
    check("leads_by_email body",
          all(b["in_campaign"] is True and b["limit"] == 100 for _, _, b in calls), True)

    calls = []

    def one_page(method, path, body=None):
        calls.append(body)
        return {"items": [{"id": "l-1", "email": "X@y.com", "campaign": "c-1"},
                          {"id": "l-2", "email": "x@y.com"}]}       # list-only row
    inst._request = one_page
    check("list-only row adds no campaign", inst.leads_by_email(["x@y.com"]), {"x@y.com": {"c-1"}})
    check("no cursor, one call", len(calls), 1)

    calls = []

    def paged(method, path, body=None):
        calls.append(body)
        if "starting_after" in body:
            return {"items": [{"id": "l-101", "email": "x@y.com", "campaign": "c-2"}],
                    "next_starting_after": "l-101"}
        full = [{"id": f"l-{i}", "email": "x@y.com", "campaign": "c-1"} for i in range(1, 100)]
        return {"items": full + [{"id": "l-100", "email": "x@y.com"}],
                "next_starting_after": "l-100"}
    inst._request = paged
    check("two campaign rows, two ids", inst.leads_by_email(["x@y.com"]), {"x@y.com": {"c-1", "c-2"}})
    check("full page is followed from the last item id",
          (len(calls), calls[1]["starting_after"]), (2, "l-100"))

    # THE 2x BUG: Instantly sets next_starting_after on every non-empty page,
    # so following the cursor alone issued an empty second POST per chunk
    # (56 requests on a 2,800-person batch). A short page is the last page.
    calls = []

    def short(method, path, body=None):
        calls.append(body)
        return {"items": [{"id": "l-1", "email": "x@y.com", "campaign": "c-1"}],
                "next_starting_after": "l-1"}
    inst._request = short
    check("short page with a cursor is one call",
          (inst.leads_by_email(["x@y.com"]), len(calls)), ({"x@y.com": {"c-1"}}, 1))
    inst.api_key = None
    calls = []
    check("leads_by_email without a key", (inst.leads_by_email(["a@b.c"]), calls), ({}, []))

    # update_campaign / rename_campaign: the pause-on-any-PATCH recovery
    # (outreach-platforms-2026-09-16.md's first step). A fake `_request`
    # models Instantly's real bug directly: any PATCH on an Active (1)
    # campaign drops it to Paused (2); `/activate` is the only way back.
    def _reactivation_client(status: int):
        client = Instantly(api_key="k", dry_run=False)
        state = {"id": "cid-a", "name": "old-name", "status": status}
        calls: list = []

        def fake(method, path, body=None):
            calls.append((method, path, body))
            if method == "GET":
                return dict(state)
            if method == "PATCH":
                state.update(body or {})
                if state["status"] == 1:
                    state["status"] = 2      # Instantly's own pause-on-PATCH bug
                return dict(state)
            if method == "POST" and path.endswith("/activate"):
                state["status"] = 1
                return dict(state)
            raise RuntimeError(f"unexpected {method} {path}")
        client._request = fake
        return client, calls, state

    def _activate_calls(calls):
        return [c for c in calls if c[0] == "POST" and c[1].endswith("/activate")]

    client, calls, state = _reactivation_client(1)          # Active before
    result = client.update_campaign("cid-a", {"email_gap": 20})
    check("Active campaign PATCHed: activate is called once",
          len(_activate_calls(calls)), 1)
    check("reactivated flag on the returned dict", result.get("reactivated"), True)
    check("reactivations counted on the client", client.reactivations, 1)
    check("status is Active again after recovery", state["status"], 1)

    client, calls, state = _reactivation_client(0)           # Draft before
    result = client.update_campaign("cid-a", {"email_gap": 20})
    check("Draft campaign PATCHed: activate is never called", _activate_calls(calls), [])
    check("no reactivated flag on a Draft campaign", result.get("reactivated"), None)
    check("reactivations stays 0 for a Draft campaign", client.reactivations, 0)

    client, calls, state = _reactivation_client(2)           # Paused before
    result = client.update_campaign("cid-a", {"email_gap": 20})
    check("Paused campaign PATCHed: activate is never called", _activate_calls(calls), [])
    check("no reactivated flag on a Paused campaign", result.get("reactivated"), None)
    check("reactivations stays 0 for a Paused campaign", client.reactivations, 0)

    client, calls, state = _reactivation_client(1)
    result = client.rename_campaign("cid-a", "new-name")
    check("rename_campaign goes through the same recovery path",
          len(_activate_calls(calls)), 1)
    check("rename_campaign reactivates and counts it too",
          (result.get("reactivated"), client.reactivations), (True, 1))
    check("rename_campaign's PATCH body is exactly {'name': ...}",
          [c[2] for c in calls if c[0] == "PATCH"], [{"name": "new-name"}])

    warned: list[str] = []
    client, calls, state = _reactivation_client(1)
    client.logger = warned.append
    client.update_campaign("cid-a", {"email_gap": 20})
    check("a re-activation is logged through the client's logger",
          len(warned) == 1 and "cid-a" in warned[0], True)

    dry = Instantly(api_key="k", dry_run=True)
    check("dry-run update_campaign never PATCHes",
          dry.update_campaign("cid-a", {"email_gap": 20}),
          {"dry_run": True, "id": "cid-a", "patch": {"email_gap": 20}})
    check("dry-run rename_campaign never PATCHes",
          dry.rename_campaign("cid-a", "x"),
          {"dry_run": True, "id": "cid-a", "patch": {"name": "x"}})
    check("a dry-run client never counts a reactivation", dry.reactivations, 0)

    refused = False
    try:
        dry.update_campaign("cid-a", {"status": 1})
    except ValueError:
        refused = True
    check("update_campaign still refuses a status key even dry", refused, True)


class _FakeAttio:
    """Duck-typed Attio for dispatch: serves the queue list and the three
    objects dispatch reads BY ID, records every write. No ATTIO_API_KEY
    needed. `query()` raises: a whole-object read is the slow path this
    locks out. `ghost_entries` are queue entries whose person was deleted."""

    def __init__(self, people, companies, enrollments=(), *, dry_run=True, log=None,
                 ghost_entries=(), fail_merge_ids=()):
        self.dry_run, self.writes_skipped = dry_run, 0
        self.log = log if log is not None else []
        self.requests: list = []
        self.batches: list = []          # ("by_ids" | "referencing", obj, [ids])
        self.merges: list = []           # (obj, record_id, values) — every merge() that landed
        # WPL2 (2026-09-16): every `create()` call's FULL body, keyed by
        # person record id — `self.log`'s bare `("create", pid)` tuple is
        # enough for ordering assertions, but the WPL2 enrollment-shape
        # tests need to inspect exactly which fields landed (`provider`,
        # `channel`, the id-slug column).
        self.created: dict[str, dict] = {}
        # Record ids (enrollment or company) whose `merge()` call raises,
        # for the `push:rollback_failed` fixture — the compensation write
        # itself failing, never the original push.
        self.fail_merge_ids = set(fail_merge_ids)
        self._records = {"people": list(people), "companies": list(companies),
                         "campaign_enrollments": list(enrollments)}
        self.entries = [{"parent_record_id": rid, "id": {"entry_id": "e-" + rid}}
                        for rid in [p["id"]["record_id"] for p in people] + list(ghost_entries)]

    def _request(self, method, path, body=None):
        self.requests.append((method, path))
        if method == "GET" and path == "/lists":
            return {"data": [{"api_slug": "campaign_queue", "id": {"list_id": "L"}}]}
        if method == "POST" and path == "/lists/L/entries/query":
            return {"data": self.entries}
        if method == "DELETE" and path.startswith("/lists/L/entries/"):
            self.log.append(("delete", path.rsplit("/", 1)[-1]))
            return {}
        raise AssertionError(f"unexpected {method} {path}")

    def query(self, obj, filter=None, limit=500):
        raise AssertionError(f"whole-object read of {obj}: dispatch must read by id")

    def by_ids(self, obj, ids):
        ids = list(dict.fromkeys(i for i in ids if i))
        self.batches.append(("by_ids", obj, ids))
        have = {r["id"]["record_id"]: r for r in self._records[obj]}
        return {i: have[i] for i in ids if i in have}

    def referencing(self, obj, attribute, ids, target_object="people"):
        ids = list(dict.fromkeys(i for i in ids if i))
        self.batches.append(("referencing", obj, ids))
        out = []
        for r in self._records[obj]:
            ref = (r.get("values") or {}).get(attribute) or []
            if ref and ref[0].get("target_record_id") in ids:
                out.append(r)
        return out

    def create(self, obj, values):
        if self.dry_run:
            self.writes_skipped += 1
            return None
        pid = values["person"][0]["target_record_id"]
        self.log.append(("create", pid))
        self.created[pid] = dict(values)
        # One id per PERSON, not a shared "enr-new" for everyone — the
        # rollback fixtures need to merge() a specific person's own
        # enrollment row, and a shared id would silently let one person's
        # compensation write land on another's.
        return {"data": {"id": {"record_id": f"enr-new-{pid}"}}}

    def merge(self, obj, record_id, values):
        """`Attio.merge`'s dry-run/write contract, duck-typed: dry run
        counts the skip and writes nothing (same as real `Attio.merge`); a
        ready-made failure (`fail_merge_ids`) raises exactly where the real
        compensation write would — never masking anything, just standing in
        for a live Attio outage."""
        if self.dry_run:
            self.writes_skipped += 1
            return None
        if record_id in self.fail_merge_ids:
            raise RuntimeError(f"attio merge failed: simulated ({obj}/{record_id})")
        self.merges.append((obj, record_id, dict(values)))
        return {"data": {}}


class _FakeInstantly:
    def __init__(self, campaigns, *, membership=None, api_key="k", dry_run=True, log=None,
                analytics=None):
        self.api_key, self.dry_run, self.pushes_skipped = api_key, dry_run, 0
        self.log = log if log is not None else []
        self._campaigns, self._membership = campaigns, membership or {}
        self.asked: list[int] = []
        # Left UNDEFINED (not even as a method returning []) unless a case
        # opts in: `preflight.fetch_lead_cap` treats a client with no
        # `campaign_analytics` at all as "cannot count" (same as no key),
        # which is exactly the pre-WP6b behaviour every other fixture in
        # this file already depends on. Only `analytics=[...]` (WP6b's
        # workspace lead-cap fixture) turns this into a real read.
        if analytics is not None:
            self.campaign_analytics = lambda: analytics

    def campaign(self, cid):
        return self._campaigns.get(cid)

    def accounts(self):
        return dict(_ACCOUNTS)

    def leads_by_email(self, emails):
        self.asked.append(len(emails))
        wanted = {e.lower() for e in emails}
        return {e: set(v) for e, v in self._membership.items() if e in wanted}

    def add_lead(self, cid, lead):
        if self.dry_run or not self.api_key:
            self.pushes_skipped += 1
            return True
        self.log.append(("add_lead", lead["email"]))
        return True


class _RejectingInstantly(_FakeInstantly):
    """Like `_FakeInstantly`, but `add_lead` raises for chosen leads
    REGARDLESS of `dry_run` — the fixture for `PushFailed`: a push that
    fails after `dispatch._enroll_and_push` has already written the
    enrollment row. `reject` is the set of lead emails to fail; every other
    lead pushes normally (dry-run-skipped exactly like `_FakeInstantly`).
    Raising ahead of the dry-run short-circuit is deliberate — the
    compensation counts must be provable in a dry run too, where nothing
    would otherwise ever fail."""

    def __init__(self, *a, reject=(), **kw):
        super().__init__(*a, **kw)
        self.reject = set(reject)

    def add_lead(self, cid, lead):
        if lead["email"] in self.reject:
            raise RuntimeError("Instantly 403: simulated push rejection")
        return super().add_lead(cid, lead)


class _UnknownOutcomeInstantly(_FakeInstantly):
    """Like `_RejectingInstantly`, but for `push:held_unknown` (WPU9, review
    F8, round two F5): `add_lead` raises `tools.linkedin.engine_client.
    EngineUnknown` for chosen emails, regardless of `dry_run` — the exact
    type `dispatch._enroll_and_push` checks for to tell an UNKNOWN
    submission outcome apart from a definite rejection. The `isinstance`
    check in `_enroll_and_push` names no vendor, so any provider's
    `add_lead` raising this type takes the same path — the plain Email
    fake is the simplest fixture for it, no LinkedIn/Unipile wiring needed
    to prove the ledger code exists and wins precedence. Raising ahead of
    the dry-run short-circuit mirrors `_RejectingInstantly` for the same
    reason: the held-not-rolled-back behaviour must be provable in a dry
    run too."""

    def __init__(self, *a, hold_unknown=(), **kw):
        super().__init__(*a, **kw)
        self.hold_unknown = set(hold_unknown)

    def add_lead(self, cid, lead):
        if lead["email"] in self.hold_unknown:
            from tools.linkedin import engine_client
            raise engine_client.EngineUnknown(
                "simulated unknown submission outcome (timeout/5xx)",
                order_key="ok-fx-heldunknown")
        return super().add_lead(cid, lead)


# WPL2/WPU9: the LinkedIn test double, alongside `_FakeInstantly` — same
# shape, different identity key. The LinkedIn provider's membership check
# is by PROFILE URL, never email (`campaigns_holding`), and its
# `accounts()` returns connected SEATS rather than mailboxes. `.name` is
# `'unipile'` — the LinkedIn engine, the only LinkedIn provider — so the
# enrollment write (`provider='unipile'`, no provider-id column) and every
# other name read are the real ones. `seats` keys are matched against
# `campaign.senders` verbatim; the default healthy seat ("seat-1", from
# name "Seat One") gives the render gate a sender first name. Pass
# `seats={}` for a no-seat fixture. `add_lead_payloads` records the EXACT
# dict `dispatch.py` handed over, in OUR vocabulary.
class _FakeUnipile:
    def __init__(self, campaigns, *, membership=None, api_key="k", dry_run=True,
                log=None, seats=None):
        self.name = "unipile"
        self.api_key, self.dry_run, self.pushes_skipped = api_key, dry_run, 0
        self.log = log if log is not None else []
        self._campaigns = campaigns
        self._membership = membership or {}          # {profile_url: {campaign ids}}
        self.add_lead_payloads: list[tuple[str, dict]] = []
        from .provider import Account
        self._seats = seats if seats is not None else {
            "seat-1": Account(email="seat-1", from_name="Seat One", healthy=True)}

    def campaign(self, cid):
        return self._campaigns.get(cid)

    def accounts(self):
        return dict(self._seats)

    def campaigns_holding(self, profile_urls):
        wanted = set(profile_urls or [])
        return {u: set(v) for u, v in self._membership.items() if u in wanted}

    def add_lead(self, cid, lead):
        self.add_lead_payloads.append((cid, dict(lead)))
        if self.dry_run or not self.api_key:
            self.pushes_skipped += 1
            return True
        self.log.append(("add_lead_li", lead.get("profile_url")))
        return True


class _RejectingUnipile(_FakeUnipile):
    """Like `_RejectingInstantly`, for the LinkedIn provider: `add_lead`
    raises a plain error (a definite rejection, never
    `engine_client.EngineUnknown`) for chosen profile URLs regardless of
    `dry_run` — the fixture for a LinkedIn `PushFailed`: a failed LinkedIn
    push rolls the enrollment back to 'Never sent' and restores the
    company's prior sweep_state, exactly like a failed Instantly/Smartlead
    push already does."""

    def __init__(self, *a, reject=(), **kw):
        super().__init__(*a, **kw)
        self.reject = set(reject)

    def add_lead(self, cid, lead):
        if lead.get("profile_url") in self.reject:
            self.add_lead_payloads.append((cid, dict(lead)))
            raise RuntimeError("LinkedIn engine 409: simulated push rejection")
        return super().add_lead(cid, lead)


@contextlib.contextmanager
def _swap(module, **attrs):
    """Temporarily replace module attributes (the clients, the ICP loader)."""
    saved = {k: getattr(module, k) for k in attrs}
    for k, v in attrs.items():
        setattr(module, k, v)
    try:
        yield
    finally:
        for k, v in saved.items():
            setattr(module, k, v)


@contextlib.contextmanager
def _env_without(*keys):
    """Pop the given `os.environ` keys for the duration of the block,
    restoring whatever was there after. `dispatch.main()`/`preflight.main()`
    (WP10) resolve `SENDING_PROVIDER` for real, going through the shared
    factory for any name other than "instantly" — the exact seam that lets
    the `_swap(dispatch, Instantly=...)`/`_swap(preflight, Instantly=...)`
    test doubles below be bypassed by nothing more than an ambient
    `SENDING_PROVIDER=smartlead` in the CALLER's shell (this unit's own
    acceptance run sets exactly that, to prove the suite is unaffected by
    it). Every CLI-level test in this file exists to exercise its fixture
    through the "instantly" branch those swaps patch; clearing the variable
    here means the shell running these tests can never change which branch
    they take."""
    import os
    saved = {k: os.environ.get(k) for k in keys}
    for k in keys:
        os.environ.pop(k, None)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _attio_class(attio):
    """A stand-in for the Attio class whose constructor returns `attio`, with
    the static helpers the modules call on the class itself."""
    from .attio import Attio

    class PatchedAttio:
        record_id = staticmethod(Attio.record_id)
        value = staticmethod(Attio.value)
        options = staticmethod(Attio.options)

        def __new__(cls, *a, **k):
            return attio
    return PatchedAttio


@contextlib.contextmanager
def _json_file(payload):
    import json
    import os
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        with open(path, "w") as f:
            json.dump(payload, f)
        yield path
    finally:
        os.unlink(path)


def _run_main(routing, attio, instantly, apply=False) -> int:
    """dispatch.main() with the two clients swapped for fakes and the ICP
    pinned to the test fixture, output captured."""
    import io
    from . import dispatch
    with _env_without("SENDING_PROVIDER"), \
            _json_file(routing) as path, \
            _swap(dispatch, Attio=_attio_class(attio), Instantly=lambda *a, **k: instantly,
                  load_icp=lambda: _ICP), \
            contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return dispatch.main(["execute", path] + (["--apply"] if apply else []))


def test_dispatch_gate() -> None:
    from .dispatch import Dispatcher, segment_key

    def dispatcher(attio, inst):
        # The ICP is injected so these fixtures never depend on icp.json:
        # editing the file (the documented "ICP changed" lever) must not
        # turn clean test leads into held ones.
        return Dispatcher(attio, inst, icp=_ICP)

    def campaign(cid, token):
        return _campaign(id=cid, name=f"Podcast/l4/owner/11-250/{token}")

    cos = {f"c-{i}": _company(f"c-{i}", name=f"Company {i}") for i in range(1, 7)}

    def batch5():
        return [_person("p-a", "Dana", "Whitfield", "dana@a.com", company="c-1"),
                _person("p-b", "Eli", "Stone", "eli@b.com", company="c-2"),
                # "Mitch," not "Mitch Walters": a whole name in first_name is
                # now greeted by its first word (normalize.greeting_first_name).
                _person("p-c", "Mitch,", "", "mitch@c.com", company="c-3"),
                _person("p-d", "Rae", "Kim", "rae@d.com", company="c-4"),
                _person("p-e", "Sam", "Park", "sam@a.com", company="c-1")]
    key = segment_key(batch5()[0], cos["c-1"])[0]

    def fakes(*, dry_run=True, api_key="k", campaigns=None, membership=None,
              people=None, enrollments=(), ghost=()):
        log: list = []
        attio = _FakeAttio(batch5() if people is None else people, cos.values(),
                           enrollments, dry_run=dry_run, log=log, ghost_entries=ghost)
        inst = _FakeInstantly(
            {"cid-a": campaign("cid-a", "podcast-invite")} if campaigns is None else campaigns,
            membership={"rae@d.com": {"cid-1"}} if membership is None else membership,
            api_key=api_key, dry_run=dry_run, log=log)
        return attio, inst, log

    # THE SLOW PATH: sweep used to walk all 38k people and 21k companies to
    # pick out the queue. Now it reads the entry people by id, then their
    # companies by id; a whole-object query() raises in the fake.
    attio, inst, log = fakes(people=batch5()[:2], ghost=["p-gone"])
    queued = dispatcher(attio, inst).sweep()
    check("sweep: deleted entry dropped", [q.record_id for q in queued], ["p-a", "p-b"])
    check("sweep: companies attached", [q.company["id"]["record_id"] for q in queued], ["c-1", "c-2"])
    check("sweep: entry ids kept", [q.entry_id for q in queued], ["e-p-a", "e-p-b"])
    check("sweep: reads by id only", [(k, o, sorted(i)) for k, o, i in attio.batches],
          [("by_ids", "people", ["p-a", "p-b", "p-gone"]), ("by_ids", "companies", ["c-1", "c-2"])])

    # History is read for the wanted people only, filtered on the reference.
    history_row = {"id": {"record_id": "enr-0"}, "values": {
        "person": [{"target_record_id": "p-a"}],
        "campaign_name": [{"value": "Podcast/l4/owner/11-250/podcast-invite"}],
        "instantly_campaign_id": [{"value": "cid-old"}]}}
    attio, inst, log = fakes(enrollments=[history_row])
    h = dispatcher(attio, inst)._history({"p-a", "p-b"})
    check("history: referencing the wanted ids", [(k, o, sorted(i)) for k, o, i in attio.batches],
          [("referencing", "campaign_enrollments", ["p-a", "p-b"])])
    check("history: tokens and ids parse",
          (h["p-a"]["tokens"], h["p-a"]["campaign_ids"], h["p-b"]["tokens"]),
          ({"podcast"}, {"cid-old"}, set()))
    attio, inst, log = fakes()
    check("history: nobody wanted, no read", (dispatcher(attio, inst)._history(set()), attio.batches),
          ({}, []))

    # Short-circuit: nothing can receive, so the queue is never read.
    broken = campaign("cid-a", "podcast-invite")
    for step, d in zip(broken["sequences"][0]["steps"], [0, 3, 5]):
        step["delay"] = d
    attio, inst, log = fakes(campaigns={"cid-a": broken})
    r = dispatcher(attio, inst).execute({key: ["cid-a"]})
    check("short-circuit note", r.get("note"), "no campaign passed pre-flight; queue not read")
    check("short-circuit reads nothing", attio.requests, [])
    check("short-circuit report", (r["preflight"]["ok"], r["unrouted_segments"]), (False, []))
    attio, inst, log = fakes(campaigns={"cid-a": broken})
    check("short-circuit exit 1", _run_main({key: ["cid-a"]}, attio, inst), 1)

    # Review fix (2026-09-16): the SAME short-circuit, but the routing
    # carries a batch allowlist (`"people": [...]`) — the exact shape that
    # used to let a routed batch vanish with no ledger entry at all
    # ("balanced: true" while 12 people were refused and unaccounted for).
    # The allowlist's own ids were already in hand before this branch ever
    # ran, so they must each stop `route:campaign_failed_preflight` rather
    # than disappear.
    attio, inst, log = fakes(campaigns={"cid-a": broken})
    r = dispatcher(attio, inst).execute({key: ["cid-a"], "people": ["p-a", "p-b"]})
    check("bounded short-circuit: still never reads the queue", attio.requests, [])
    check("bounded short-circuit: unrouted_people counts the allowlist",
          r["unrouted_people"], 2)
    route = next(s for s in r["stages"] if s["name"] == "route")
    check("bounded short-circuit: route stage balanced",
          (route["arrived"], route["passed"], len(route["stopped"])), (2, 0, 2))
    check("bounded short-circuit: every allowlisted id stopped with a reason",
          sorted((s["id"], s["reason"]) for s in route["stopped"]),
          [("p-a", "route:campaign_failed_preflight"), ("p-b", "route:campaign_failed_preflight")])
    dispatch_stg = next(s for s in r["stages"] if s["name"] == "dispatch")
    check("bounded short-circuit: dispatch stage also balanced",
          (dispatch_stg["arrived"], dispatch_stg["passed"], len(dispatch_stg["stopped"])),
          (2, 2, 0))
    check("bounded short-circuit: ledger balanced overall", r["balanced"], True)

    # The BCC guard survives inside the gate: that campaign receives nobody.
    nobcc = campaign("cid-nobcc", "advisor-invite")
    nobcc["bcc_list"] = []
    ava = _person("p-f", "Ava", "Long", "ava@f.com", company="c-5", seniority="C-suite")
    key2 = segment_key(ava, cos["c-5"])[0]
    attio, inst, log = fakes(dry_run=False,
                             campaigns={"cid-a": campaign("cid-a", "podcast-invite"), "cid-nobcc": nobcc},
                             people=batch5() + [ava])
    r = dispatcher(attio, inst).execute({key: ["cid-a"], key2: ["cid-nobcc"]})
    pc = r["preflight"]["campaigns"]["cid-nobcc"]
    check("bcc: still listed", r["campaigns_missing_bcc"], ["cid-nobcc"])
    check("bcc: judged", (pc["has_bcc"], pc["checks"]["bcc"], pc["ok"]), (False, False, False))
    check("bcc: segment stays queued", r["unrouted_segments"], [{"key": key2, "count": 1}])
    check("bcc: nobody pushed into it",
          [e for e in log if e in (("create", "p-f"), ("add_lead", "ava@f.com"))], [])
    # Ava's segment has no live campaign, so her history AND her company
    # (c-5) are never read — neither by `_history` nor by WP6b's
    # `fetch_account_views`, which reads account state for the routed
    # batch's companies (people-by-company, then enrollment-by-company).
    referencing_calls = [(o, sorted(i)) for k, o, i in attio.batches if k == "referencing"]
    check("history: routed people only",
          referencing_calls[0], ("campaign_enrollments", ["p-a", "p-b", "p-c", "p-d", "p-e"]))
    check("account views: routed companies only, not Ava's c-5",
          referencing_calls[1:],
          [("people", ["c-1", "c-2", "c-3", "c-4"]),
           ("campaign_enrollments", ["c-1", "c-2", "c-3", "c-4"])])

    # Dry run, mixed batch: A and B clean, C has a full name in first_name,
    # D is already in an Instantly campaign, E is a second person at A's
    # company — and now PASSES (2026-09-15: no slice on either A or E, and
    # room under the account cap, so the old one-person-per-company hold no
    # longer applies).
    attio, inst, log = fakes()
    r = dispatcher(attio, inst).execute({key: ["cid-a"]})
    check("dry: counts", (r["routed"], r["held_preflight"], r["already_in_instantly"]),
          (3, 1, 1))
    check("dry: preflight not ok", r["preflight"]["ok"], False)
    check("dry: verdicts",
          sorted((f["record_id"], f["code"]) for f in r["preflight"]["leads"]["failures"]),
          [("p-c", "first_name"), ("p-d", "in_campaign")])
    check("dry: one membership question", inst.asked, [5])
    check("dry: nothing written", log, [])
    check("dry: writes suppressed", (attio.writes_skipped, inst.pushes_skipped), (7, 3))
    # Exit 0 since 2026-09-15: leads are held but the rest were routed, so
    # the run is a normal partial day, not a hard stop. The held leads still
    # shout on stderr and still ride in `report.preflight` — see
    # `dispatch.verdict` and `test_dispatch_exit_codes`.
    attio, inst, log = fakes()
    check("dry: leads held but the rest routed, exit 0", _run_main({key: ["cid-a"]}, attio, inst), 0)

    # Apply, same batch: enrollment row, then push, then dequeue, per person.
    # E now goes through too (see above) — only C (bad first_name) is held.
    attio, inst, log = fakes(dry_run=False)
    r = dispatcher(attio, inst).execute({key: ["cid-a"]})

    def in_order(rid, email, entry):
        steps = [("create", rid), ("add_lead", email), ("delete", entry)]
        return all(s in log for s in steps) and [log.index(s) for s in steps] == sorted(
            log.index(s) for s in steps)
    check("apply: A enroll, push, dequeue", in_order("p-a", "dana@a.com", "e-p-a"), True)
    check("apply: B enroll, push, dequeue", in_order("p-b", "eli@b.com", "e-p-b"), True)
    check("apply: E enroll, push, dequeue", in_order("p-e", "sam@a.com", "e-p-e"), True)
    check("apply: D dequeued only",
          [e for e in log if e[1] in ("p-d", "rae@d.com", "e-p-d")], [("delete", "e-p-d")])
    check("apply: C untouched, held on first_name",
          [e for e in log if e[1] in ("p-c", "mitch@c.com", "e-p-c")], [])
    check("apply: counts",
          (r["routed"], r["pushed"], r["already_in_instantly"], r["held_preflight"]), (3, 3, 1, 1))

    # Clean batch over two campaigns: even split, exit 0.
    four = [_person("p-1", "Dana", "Whitfield", "1@x1.com", company="c-1"),
            _person("p-2", "Eli", "Stone", "2@x2.com", company="c-2"),
            _person("p-3", "Rae", "Kim", "3@x3.com", company="c-3"),
            _person("p-4", "Sam", "Park", "4@x4.com", company="c-4")]
    two = {"cid-a": campaign("cid-a", "podcast-invite"), "cid-b": campaign("cid-b", "advisor-invite")}
    attio, inst, log = fakes(dry_run=False, campaigns=two, membership={}, people=four)
    r = dispatcher(attio, inst).execute({key: ["cid-a", "cid-b"]})
    check("clean: ok", (r["preflight"]["ok"], r["exhausted_use_cases"]), (True, 0))
    check("clean: even split", sorted(v["routed"] for v in r["by_campaign"].values()), [2, 2])
    attio, inst, log = fakes(dry_run=False, campaigns=two, membership={}, people=four)
    check("clean: exit 0", _run_main({key: ["cid-a", "cid-b"]}, attio, inst, apply=True), 0)

    # Self-heal kept: an enrollment row for this exact campaign, no push.
    enrolled = {"id": {"record_id": "enr-1"}, "values": {
        "person": [{"target_record_id": "p-1"}],
        "campaign_name": [{"value": "PM list all in one"}],
        "instantly_campaign_id": [{"value": "cid-a"}]}}
    attio, inst, log = fakes(dry_run=False, membership={}, people=four[:1], enrollments=[enrolled])
    r = dispatcher(attio, inst).execute({key: ["cid-a"]})
    check("self-heal: counted, removed, not pushed", (r["already_enrolled"], log),
          (1, [("delete", "e-p-1")]))

    # No Instantly key: a dry run passes campaigns through unverified (as
    # before); an apply refuses them all, since nothing could be pushed.
    attio, inst, log = fakes(api_key=None, membership={}, people=four)
    r = dispatcher(attio, inst).execute({key: ["cid-a"]})
    pc = r["preflight"]["campaigns"]["cid-a"]
    check("no key dry: unverified pass", (pc["ok"], pc.get("skipped")),
          (True, "INSTANTLY_API_KEY not set"))
    check("no key dry: routed, membership unchecked",
          (r["routed"], r["preflight"]["leads"]["membership_checked"]), (4, False))
    attio, inst, log = fakes(api_key=None, dry_run=False, membership={}, people=four)
    r = dispatcher(attio, inst).execute({key: ["cid-a"]})
    pc = r["preflight"]["campaigns"]["cid-a"]
    check("no key apply: refused",
          (pc["ok"], any("INSTANTLY_API_KEY" in f for f in pc["failures"])), (False, True))
    check("no key apply: nothing routed", (r["routed"], log), (0, []))

    # Holds never skew the A/B split: the even split is over who actually goes.
    six = four + [_person("p-5", "Mitch,", "", "5@x5.com", company="c-5"),
                  _person("p-6", "Jo,", "", "6@x6.com", company="c-6")]
    attio, inst, log = fakes(campaigns=two, membership={}, people=six)
    r = dispatcher(attio, inst).execute({key: ["cid-a", "cid-b"]})
    check("holds do not skew the split",
          (sorted(v["routed"] for v in r["by_campaign"].values()), r["held_preflight"]), ([2, 2], 2))

    # The lead gate judges against the ICP given to the Dispatcher, never the
    # on-disk icp.json: a Solar ICP holds every one of the clean four.
    attio, inst, log = fakes(campaigns=two, membership={}, people=four)
    r = Dispatcher(attio, inst, icp={**_ICP, "niche": "Solar"}).execute({key: ["cid-a", "cid-b"]})
    check("icp injected", (r["routed"], r["held_preflight"],
                           sorted({f["code"] for f in r["preflight"]["leads"]["failures"]})),
          (0, 4, ["icp"]))

    # THE BUG: X passed pre-flight and claimed the company slot, then execute
    # held X for a missing Required variable; Y was held as "kept X" and both
    # stayed queued, so every run repeated it. A person execute will drop
    # anyway must not claim a slot — still true since 2026-09-15's account-cap
    # rewrite (X stays out of `kept`), but now Z ALSO fits: none of X/Y/Z
    # carry a `slice`, so nothing collides, and the account cap is 4, not 1
    # — Z is a second (really: second-of-two-admitted) person at C under
    # room, not a fifth over it.
    plain = campaign("cid-a", "podcast-invite")
    for step in plain["sequences"][0]["steps"]:
        for v in step["variants"]:
            v["body"] = "plain {{firstName}}"        # no hook in the COPY
    x = _person("p-x", "Xena", "Ward", "x@one.com", company="c-1", hook=None)
    y = _person("p-y", "Yuri", "Bell", "y@one.com", company="c-1")
    z = _person("p-z", "Zed", "Cole", "z@one.com", company="c-1")
    require = {key: {"campaigns": ["cid-a"], "require": ["outreach_hook"]}}
    attio, inst, log = fakes(dry_run=False, campaigns={"cid-a": plain}, membership={}, people=[x, y, z])
    r = dispatcher(attio, inst).execute(require)
    # WPL2 (requirement #7, 2026-09-16): `Lead.needs_hook` now also fires
    # off the TAB's declared `require` (here `["outreach_hook"]`), not only
    # the copy — so X (who has no hook at all) is now caught at PREFLIGHT
    # ("hook", the gate working even though this campaign's copy itself
    # never references {{outreach_hook}}) rather than surviving preflight
    # clean and only being held later by the push-stage missing-variable
    # guard. X is excluded from `people` before `assign()` runs (same
    # "never claims a slot" outcome as before, now via `held_preflight`
    # instead of `held_missing_variables`); Y and Z both carry a real hook
    # by the `_person` default, so neither is caught by anything and both
    # push clean.
    check("blocked: missing variable does not claim a slot, Y and Z both fit",
          (r["routed"], r["held_missing_variables"], r["held_preflight"],
           sorted(e[1] for e in log if e[0] == "add_lead")),
          (2, 0, 1, ["y@one.com", "z@one.com"]))
    check("blocked: X is the one preflight failure, on 'hook' — the tab's "
          "declared requirement catching what the copy itself would have missed",
          [(f["record_id"], f["code"]) for f in r["preflight"]["leads"]["failures"]],
          [("p-x", "hook")])
    # Same with an exhausted use case: X has been through podcast-invite.
    enr_x = {"id": {"record_id": "enr-x"}, "values": {
        "person": [{"target_record_id": "p-x"}],
        "campaign_name": [{"value": "Podcast/l4/owner/11-250/podcast-invite"}],
        "instantly_campaign_id": [{"value": "cid-old"}]}}
    x2 = _person("p-x", "Xena", "Ward", "x@one.com", company="c-1")
    attio, inst, log = fakes(dry_run=False, membership={}, people=[x2, y], enrollments=[enr_x])
    r = dispatcher(attio, inst).execute({key: ["cid-a"]})
    check("blocked: exhausted does not claim the slot",
          (r["routed"], r["exhausted_use_cases"], r["held_preflight"],
           [e for e in log if e[0] == "add_lead"]),
          (1, 1, 0, [("add_lead", "y@one.com")]))
    # Control: with nothing blocking X, and no `require` in this routing,
    # both X and Y fit under the account cap.
    attio, inst, log = fakes(dry_run=False, campaigns={"cid-a": plain}, membership={}, people=[x, y])
    r = dispatcher(attio, inst).execute({key: ["cid-a"]})
    check("blocked: control, both go",
          (r["routed"], r["held_preflight"],
           sorted(e[1] for e in log if e[0] == "add_lead")),
          (2, 0, ["x@one.com", "y@one.com"]))


def test_planner_writeback() -> None:
    """`dispatch.planner_writeback` (WP6b): `execute(..., planner_run=...)`
    calls `tools.planner.writeback` after a successful run, import-guarded
    since tools/planner is built in parallel. `tools.planner` may already
    be a real (in-progress) package on disk, so every case here swaps
    `sys.modules['tools.planner']` for a controlled double and restores
    whatever was there before — never asserting against the real package,
    which this unit does not own."""
    import types
    from .dispatch import Dispatcher, segment_key

    def campaign(cid, token):
        return _campaign(id=cid, name=f"Podcast/l4/owner/11-250/{token}")

    def one_clean_dispatcher(*, dry_run=True):
        co = _company("c-wb")
        person = _person("p-wb", "Wren", "Back", "wren@wb.com", company="c-wb")
        key = segment_key(person, co)[0]
        attio = _FakeAttio([person], [co], [], dry_run=dry_run)
        inst = _FakeInstantly({"cid-a": campaign("cid-a", "podcast-invite")},
                              membership={}, dry_run=dry_run)
        return Dispatcher(attio, inst, icp=_ICP), {key: ["cid-a"]}, attio

    @contextlib.contextmanager
    def fake_planner_module(fn):
        """Installs a fake `tools.planner` (a plain module object with a
        `writeback` attribute) for the duration of the block, restoring
        whatever `sys.modules` held before — the real in-progress package,
        or nothing at all."""
        prior = sys.modules.get("tools.planner")
        fake = types.ModuleType("tools.planner")
        if fn is not None:
            fake.writeback = fn
        sys.modules["tools.planner"] = fake
        try:
            yield fake
        finally:
            if prior is None:
                sys.modules.pop("tools.planner", None)
            else:
                sys.modules["tools.planner"] = prior

    # (a) a working writeback: called=True, and it receives exactly the
    # documented contract kwargs.
    calls: list[dict] = []

    def writeback_ok(report, *, planner_run, attio=None, apply=False):
        calls.append({"report_is_dict": isinstance(report, dict),
                      "planner_run": planner_run, "attio": attio, "apply": apply})
        return {"went": 1}

    d, routing, attio = one_clean_dispatcher(dry_run=True)
    with fake_planner_module(writeback_ok):
        r = d.execute(routing, planner_run="run-1", write_run_report=False)
    check("(a) called is True", r["planner_writeback"]["called"], True)
    check("(a) result comes back from the real call", r["planner_writeback"]["result"], {"went": 1})
    check("(a) contract kwargs: planner_run, attio, apply match",
          (calls[0]["planner_run"], calls[0]["attio"] is attio, calls[0]["apply"]),
          ("run-1", True, False))          # dry_run=True -> apply=False
    check("(a) the report handed in is the real dict", calls[0]["report_is_dict"], True)

    # apply=True mirrors attio.dry_run being False.
    d2, routing2, attio2 = one_clean_dispatcher(dry_run=False)
    calls.clear()
    with fake_planner_module(writeback_ok):
        r2 = d2.execute(routing2, planner_run="run-2", write_run_report=False)
    check("(a) apply mirrors attio.dry_run", calls[0]["apply"], True)
    check("(a) apply run still returns called True", r2["planner_writeback"]["called"], True)

    # (b) a raising writeback never crashes execute — it's a report line.
    def writeback_raises(report, *, planner_run, attio=None, apply=False):
        raise RuntimeError("boom")

    d3, routing3, _ = one_clean_dispatcher(dry_run=True)
    with fake_planner_module(writeback_raises):
        r3 = d3.execute(routing3, planner_run="run-3", write_run_report=False)
    check("(b) called is False", r3["planner_writeback"]["called"], False)
    check("(b) reason names the raise", "raised" in r3["planner_writeback"]["reason"], True)
    check("(b) execute still returns a normal, balanced report",
          (r3["balanced"], r3["routed"]), (True, 1))

    # (c) tools.planner not importable at all — None in sys.modules is the
    # standard way to force ImportError without touching the real package.
    d4, routing4, _ = one_clean_dispatcher(dry_run=True)
    prior = sys.modules.get("tools.planner")
    sys.modules["tools.planner"] = None
    try:
        r4 = d4.execute(routing4, planner_run="run-4", write_run_report=False)
    finally:
        if prior is None:
            sys.modules.pop("tools.planner", None)
        else:
            sys.modules["tools.planner"] = prior
    check("(c) called is False", r4["planner_writeback"]["called"], False)
    check("(c) reason names the import failure",
          "tools.planner not importable" in r4["planner_writeback"]["reason"], True)
    check("(c) execute still returns normally", r4["balanced"], True)

    # (d) no --planner-run at all: writeback is never attempted.
    d5, routing5, _ = one_clean_dispatcher(dry_run=True)
    with fake_planner_module(writeback_ok) as fake5:
        calls.clear()
        r5 = d5.execute(routing5, write_run_report=False)          # no planner_run kwarg
    check("(d) planner_writeback is None, not attempted", r5["planner_writeback"], None)
    check("(d) the fake was never called", calls, [])

    # (e) the early "no campaign passed pre-flight" short-circuit sets its
    # own literal and never reaches the real writeback call at all, even
    # with planner_run given.
    broken = campaign("cid-a", "podcast-invite")
    for step, delay in zip(broken["sequences"][0]["steps"], [0, 3, 5]):
        step["delay"] = delay          # the classic [0,3,5] bug: fails delays_ok
    co = _company("c-broken")
    person = _person("p-broken", "Bee", "Kaye", "bee@bk.com", company="c-broken")
    key = segment_key(person, co)[0]
    attio_e = _FakeAttio([person], [co], [], dry_run=True)
    inst_e = _FakeInstantly({"cid-a": broken}, membership={}, dry_run=True)
    d6 = Dispatcher(attio_e, inst_e, icp=_ICP)
    with fake_planner_module(writeback_ok):
        calls.clear()
        r6 = d6.execute({key: ["cid-a"]}, planner_run="run-6", write_run_report=False)
    check("(e) early short-circuit literal, writeback never called",
          (r6["planner_writeback"], calls), ({"called": False, "reason": "no campaign passed pre-flight"}, []))

    # (f) THE DEFECT FIX (2026-09-16): `_finish` used to call
    # `planner_writeback` BEFORE `rep['ledger']`/`rep['stages']` were ever
    # set, so the live `--apply --planner-run` hot path always handed the
    # planner's own write-back a report with no per-stage id detail at
    # all — only the top-level counters. `writeback_capture` records the
    # actual dict `tools.planner.writeback` receives; it must already carry
    # a `stages` list with a `push` stage, and its top-level `pushed` must
    # equal this run's own `pushed` count, not zero or missing.
    captured: list[dict] = []

    def writeback_capture(report, *, planner_run, attio=None, apply=False):
        captured.append(report)
        return {"went": 1}

    d7, routing7, _ = one_clean_dispatcher(dry_run=False)          # apply: a real push happens
    with fake_planner_module(writeback_capture):
        r7 = d7.execute(routing7, planner_run="run-7", write_run_report=False)
    seen = captured[0]
    push_stage = next((s for s in seen.get("stages", []) if s.get("name") == "push"), None)
    check("(f) writeback receives a `stages` list with a `push` stage",
          push_stage is not None, True)
    check("(f) that push stage's own passed count matches this run's pushed",
          push_stage["passed"] if push_stage else None, r7["pushed"])
    check("(f) the report handed to writeback carries the run's real pushed count",
          (seen.get("pushed"), r7["pushed"]), (1, 1))
    check("(f) the write-back result lands in the persisted/returned report",
          r7["planner_writeback"], {"called": True, "reason": "ok", "result": {"went": 1}})


def test_dispatch_lead_cap_integration() -> None:
    """WP6b's workspace lead-cap guard, through the real `Dispatcher.execute`
    path (fake Attio + fake Instantly, no network): one segment, one live
    campaign, one lead — but the workspace is already over the 25,000 cap,
    so the whole batch is refused before any per-lead judging runs."""
    from .dispatch import Dispatcher, segment_key

    co = _company("co-cap")
    person = _person("p-cap", "Cap", "Ping", "cap@x.example", company="co-cap")
    key = segment_key(person, co)[0]
    campaign = _campaign(id="cid-a", name="Podcast/l4/owner/11-250/podcast-invite")

    attio = _FakeAttio([person], [co], [], dry_run=False)
    # held (25,000) + incoming (1) > the 25,000 limit -> over.
    inst = _FakeInstantly({"cid-a": campaign}, membership={}, dry_run=False,
                          analytics=[{"leads_count": 25_000}])

    d = Dispatcher(attio, inst, icp=_ICP)
    report = d.execute({key: ["cid-a"]}, write_run_report=False)

    check("dispatch integration: ledger balances", report["balanced"], True)
    preflight_stage = next(s for s in report["ledger"] if s["name"] == "preflight")
    check("dispatch integration: exactly one preflight row",
          len(preflight_stage["stopped"]), 1)
    check("dispatch integration: it stops on gate:lead_cap",
          preflight_stage["stopped"][0]["reason"], "gate:lead_cap")
    check("dispatch integration: nothing pushed", report["pushed"], 0)
    check("dispatch integration: zero enrollment rows created",
          [e for e in attio.log if e[0] == "create"], [])
    check("dispatch integration: the run report carries a lead_cap block",
          report["preflight"]["lead_cap"] is not None
          and report["preflight"]["lead_cap"]["over"] is True, True)
    check("dispatch integration: the run report carries a capacity block",
          report["preflight"]["capacity"] is not None
          and report["preflight"]["capacity"]["checked"] is True, True)


def test_dispatch_capacity_counts_live_mailboxes_only() -> None:
    """2026-10-12: the run report's `daily_send_capacity` summed every
    healthy inbox, including mailboxes attached to no campaign. It now sums
    the healthy mailboxes on at least one live campaign; the old sum stays
    under `all_healthy_capacity`. Report only: nothing is gated on it."""
    from .dispatch import Dispatcher, segment_key
    from .instantly import to_campaign

    class _Fleet(_FakeInstantly):
        def accounts(self):
            fleet = {e: {**a, "status": 1, "daily_limit": 20 if e.startswith("a") else 30}
                     for e, a in _ACCOUNTS.items()}
            fleet["idle@send.com"] = {"email": "idle@send.com", "first_name": "Idle",
                                      "last_name": "Box", "status": 1, "daily_limit": 40}
            return fleet

        def campaigns(self):
            return [to_campaign(c) for c in self._campaigns.values()]

    co = _company("co-capacity")
    person = _person("p-capacity", "Cap", "Acity", "capacity@x.example", company="co-capacity")
    attio = _FakeAttio([person], [co], [])
    inst = _Fleet({"cid-a": _campaign()}, membership={})
    report = Dispatcher(attio, inst, icp=_ICP).execute({segment_key(person, co)[0]: ["cid-a"]})
    cap = report["preflight"]["capacity"]
    check("capacity: only the live campaign's two senders count, the idle inbox does not",
          (cap["daily_send_capacity"], cap["healthy_in_live_campaigns"],
           cap["all_healthy_capacity"], cap["healthy"]), (50, 2, 90, 3))
    check("capacity: informational, the lead still routes", report["routed"], 1)


class _NamedProvider:
    """The minimal provider surface `Dispatcher._enroll_and_push`/`_history`
    touch, with an explicit `.name` — WP15's enrollment-write tests need a
    provider that answers a specific name, not the real Instantly/Smartlead
    client."""

    def __init__(self, name: str, *, api_key: str = "k", dry_run: bool = False):
        self.name = name
        self.api_key = api_key
        self.dry_run = dry_run
        self.pushes_skipped = 0

    def add_lead(self, cid, lead):
        if self.dry_run:
            self.pushes_skipped += 1
        return True

    def accounts(self):
        # `_ACCOUNTS` (this file's shared fixture) carries the two sender
        # addresses `_campaign()`'s `email_list` names, so a full
        # `execute()` run through this provider judges senders exactly like
        # every other Instantly-fixture test does.
        return dict(_ACCOUNTS)


class _CapturingEnrollmentAttio:
    """Just enough Attio for `_enroll_and_push`: records every `create()`
    body whole (not just a log tuple), so a test can inspect exactly which
    keys landed — the thing ENR-1/ENR-2 exist to prove."""

    def __init__(self):
        self.dry_run = False
        self.writes_skipped = 0
        self.created: list[tuple[str, dict]] = []

    def create(self, obj, values):
        self.created.append((obj, dict(values)))
        return {"data": {"id": {"record_id": "enr-captured"}}}

    def _request(self, method, path, body=None):
        # `_remove_entry` no-ops when `entry_id` is None (every test below
        # passes one), so this only exists to fail loudly if that changes.
        raise AssertionError(f"unexpected {method} {path}")


def test_enr1_instantly_enrollment_writes_instantly_slug() -> None:
    """ENR-1: an Instantly-named provider writes `instantly_campaign_id` +
    `provider` on the enrollment it creates, and never touches
    `smartlead_campaign_id` — the byte-identical-plus-`provider` shape the
    unit spec asks for."""
    from .dispatch import Dispatcher, ENROLLMENTS, Queued

    attio = _CapturingEnrollmentAttio()
    d = Dispatcher(attio, _NamedProvider("instantly"), icp=_ICP)
    person = _person("p-enr1", "Dana", "Whitfield", "dana@enr1.example", company="co-enr1")
    company = _company("co-enr1")
    d._enroll_and_push(Queued(person=person, company=company, entry_id=None),
                       "cid-1", "Some Campaign")

    check("ENR-1 exactly one enrollment created", len(attio.created), 1)
    obj, body = attio.created[0]
    check("ENR-1 object", obj, ENROLLMENTS)
    check("ENR-1 instantly_campaign_id", body.get("instantly_campaign_id"), "cid-1")
    check("ENR-1 provider", body.get("provider"), "instantly")
    check("ENR-1 no smartlead_campaign_id", "smartlead_campaign_id" in body, False)


def test_enr2_smartlead_enrollment_writes_smartlead_slug_never_instantly() -> None:
    """ENR-2: the assertion that proves Instantly history is never touched
    by a Smartlead push — `instantly_campaign_id` must be absent, not just
    unequal to something."""
    from .dispatch import Dispatcher, ENROLLMENTS, Queued

    attio = _CapturingEnrollmentAttio()
    d = Dispatcher(attio, _NamedProvider("smartlead"), icp=_ICP)
    person = _person("p-enr2", "Eli", "Stone", "eli@enr2.example", company="co-enr2")
    company = _company("co-enr2")
    d._enroll_and_push(Queued(person=person, company=company, entry_id=None),
                       "4001", "Some Campaign")

    check("ENR-2 exactly one enrollment created", len(attio.created), 1)
    obj, body = attio.created[0]
    check("ENR-2 object", obj, ENROLLMENTS)
    check("ENR-2 smartlead_campaign_id", body.get("smartlead_campaign_id"), "4001")
    check("ENR-2 provider", body.get("provider"), "smartlead")
    check("ENR-2 no instantly_campaign_id (Instantly history never touched)",
          "instantly_campaign_id" in body, False)


def test_enr3_unipile_enrollment_writes_no_provider_id_column() -> None:
    """ENR-3: a LinkedIn engine push (`unipile`) writes NO provider-id
    column at all — its `campaign_name` is its identity
    (context/process/12-linkedin-engine-prd.md §5.3 row 1: person, company,
    campaign_name, enrolled_date, channel=LinkedIn, provider=unipile,
    outcome=Active). `enrollment_id_slug('unipile')` used to raise
    ValueError inside the enrollment write, before the push, so every
    LinkedIn push stopped `push:failed`; it now answers None. Every other
    unknown name — the retired `heyreach` included (HeyReach retired
    2026-09-24) — still raises ValueError."""
    from .dispatch import Dispatcher, ENROLLMENTS, Queued, enrollment_id_slug

    check("ENR-3 instantly slug unchanged", enrollment_id_slug("instantly"),
          "instantly_campaign_id")
    check("ENR-3 smartlead slug unchanged", enrollment_id_slug("smartlead"),
          "smartlead_campaign_id")
    check("ENR-3 unipile writes no provider-id column", enrollment_id_slug("unipile"), None)
    for retired in ("heyreach", "bogus"):
        try:
            enrollment_id_slug(retired)
            FAILURES.append(f"ENR-3 enrollment_id_slug({retired!r}) should raise ValueError")
        except ValueError as e:
            check(f"ENR-3 {retired!r} raises ValueError naming it", retired in str(e), True)

    attio = _CapturingEnrollmentAttio()
    li = _NamedProvider("unipile")
    pushed: list = []
    li.add_lead = lambda cid, lead: pushed.append((cid, lead)) or True
    d = Dispatcher(attio, _NamedProvider("smartlead"), icp=_ICP, linkedin_provider=li)
    person = _person("p-enr3", "Liam", "Reach", "liam@enr3.example", company="co-enr3",
                     linkedin="https://www.linkedin.com/in/liam-enr3")
    company = _company("co-enr3")
    d._enroll_and_push(Queued(person=person, company=company, entry_id=None),
                       "camp-li-enr3", "li/podcast/L4/Owner/no-note",
                       provider=li, channel="LinkedIn")

    check("ENR-3 exactly one enrollment created", len(attio.created), 1)
    obj, body = attio.created[0] if attio.created else (None, {})
    check("ENR-3 object", obj, ENROLLMENTS)
    check("ENR-3 provider/channel/outcome",
          (body.get("provider"), body.get("channel"), body.get("outcome")),
          ("unipile", "LinkedIn", "Active"))
    check("ENR-3 campaign_name is the identity", body.get("campaign_name"),
          "li/podcast/L4/Owner/no-note")
    check("ENR-3 NO provider-id column of any kind",
          sorted(k for k in body if k.endswith("_campaign_id")), [])
    check("ENR-3 the push itself went ahead, after the write",
          [cid for cid, _ in pushed], ["camp-li-enr3"])


def test_hist3_history_skips_campaign_ids_for_unipile_and_retired_rows() -> None:
    """HIST-3: `_history` reads each row's OWN `provider`. A `unipile` row
    (no provider-id column by design) and a retired-provider row (a
    `heyreach` history row, whose provider this map no longer knows) both
    still record their use-case token — the re-touch memory — but contribute
    no campaign id; an Instantly row's id is read exactly as before."""
    from .dispatch import Dispatcher

    rows = [
        {"id": {"record_id": "enr-h3-unipile"}, "values": {
            "person": [{"target_record_id": "p-h3"}],
            "provider": [{"option": {"title": "unipile"}}],
            "campaign_name": [{"value": "li/podcast/L4/Owner/no-note"}]}},
        {"id": {"record_id": "enr-h3-retired"}, "values": {
            "person": [{"target_record_id": "p-h3"}],
            "provider": [{"option": {"title": "heyreach"}}],
            "campaign_name": [{"value": "li/mentorship/L4/Owner/note"}],
            "heyreach_campaign_id": [{"value": "900001"}]}},
        {"id": {"record_id": "enr-h3-instantly"}, "values": {
            "person": [{"target_record_id": "p-h3"}],
            "campaign_name": [{"value": "Ops/l3/ops-leader/11-250/triage-escalation"}],
            "instantly_campaign_id": [{"value": "cid-h3"}]}},
    ]
    attio = _FakeAttio([], [], rows, dry_run=True)
    h = Dispatcher(attio, _FakeInstantly({}), icp=_ICP)._history({"p-h3"})
    check("HIST-3 every row's use-case token recorded",
          h["p-h3"]["tokens"], {"podcast", "mentorship", "triage-escalation"})
    check("HIST-3 only the Instantly row contributes a campaign id",
          h["p-h3"]["campaign_ids"], {"cid-h3"})


def test_hist1_and_hist2_history_reads_only_the_current_providers_column() -> None:
    """HIST-1/HIST-2: enrollment rows carrying ONLY `instantly_campaign_id`
    for a person whose next pick routes to the same-spelled campaign id
    ('cid-x') — a Smartlead-named dispatcher must NOT consult that column
    (the person is not stopped `push:already_enrolled`, HIST-1), while an
    Instantly-named dispatcher still does (today's behaviour, unchanged,
    HIST-2). Full `execute()` path, not just `_history`, so the assertion is
    the actual externally-visible stop code."""
    from .dispatch import Dispatcher, segment_key

    def build(name: str):
        co = _company(f"co-hist-{name}")
        person = _person(f"p-hist-{name}", "Dana", "Whitfield",
                         f"dana@hist-{name}.example", company=f"co-hist-{name}")
        key = segment_key(person, co)[0]
        campaign = _campaign(id="cid-x", name="Podcast/l4/owner/11-250/podcast-invite")
        # The enrollment's `campaign_name` deliberately carries a DIFFERENT
        # use-case token than the campaign being routed to now (a renamed
        # campaign's history, in real life) — so `assign`'s re-touch rule
        # (which reads `campaign_name`, unchanged by this unit) never
        # exhausts the pick before the campaign-id check under test even
        # gets a chance to run.
        enr_row = {
            "id": {"record_id": f"enr-hist-{name}"},
            "values": {
                "person": [{"target_record_id": f"p-hist-{name}"}],
                "campaign_name": [{"value": "Podcast/l4/owner/11-250/old-podcast-name"}],
                "instantly_campaign_id": [{"value": "cid-x"}],
            },
        }
        attio = _FakeAttio([person], [co], [enr_row], dry_run=False)
        provider = _NamedProvider(name, dry_run=False)
        provider._campaigns = {"cid-x": campaign}
        provider.campaign = lambda cid, _p=provider: _p._campaigns.get(cid)
        provider.leads_by_email = lambda emails: {}
        d = Dispatcher(attio, provider, icp=_ICP)
        report = d.execute({key: ["cid-x"]}, write_run_report=False)
        push_stage = next(s for s in report["ledger"] if s["name"] == "push")
        stopped = {r["id"]: r["reason"] for r in push_stage["stopped"]}
        return report, stopped, f"p-hist-{name}"

    report1, stopped1, pid1 = build("smartlead")
    check("HIST-1 smartlead: ledger balances", report1["balanced"], True)
    check("HIST-1 smartlead: NOT stopped push:already_enrolled",
          stopped1.get(pid1), None)
    check("HIST-1 smartlead: actually pushed", report1["pushed"], 1)

    report2, stopped2, pid2 = build("instantly")
    check("HIST-2 instantly: ledger balances", report2["balanced"], True)
    check("HIST-2 instantly: IS stopped push:already_enrolled",
          stopped2.get(pid2), "push:already_enrolled")


def test_mem1_membership_prefers_campaigns_holding() -> None:
    """MEM-1: a fake exposing ONLY `campaigns_holding` (the SmartleadProvider
    shape) — `fetch_membership` must use it; today, before the WP15 fix,
    this raised AttributeError."""
    from .preflight import fetch_membership

    class _OnlyHolding:
        def __init__(self):
            self.calls: list[list[str]] = []

        def campaigns_holding(self, emails):
            self.calls.append(list(emails))
            return {"a@x.example": {"cid-1"}}

    p = _OnlyHolding()
    result = fetch_membership(p, ["a@x.example"])
    check("MEM-1 result", result, {"a@x.example": {"cid-1"}})
    check("MEM-1 called campaigns_holding", p.calls, [["a@x.example"]])


def test_mem2_membership_falls_back_to_leads_by_email() -> None:
    """MEM-2: a fake exposing ONLY `leads_by_email` (the pre-WP10 fixture
    shape) — still works, unmodified."""
    from .preflight import fetch_membership

    class _OnlyLeadsByEmail:
        def leads_by_email(self, emails):
            return {"b@x.example": {"cid-2"}}

    result = fetch_membership(_OnlyLeadsByEmail(), ["b@x.example"])
    check("MEM-2 result", result, {"b@x.example": {"cid-2"}})


def test_cap1_lead_cap_prefers_provider_lead_cap() -> None:
    """CAP-1: a fake whose `lead_cap(incoming)` returns a dict —
    `fetch_lead_cap` returns it with `source == "provider.lead_cap"`, and
    the 25,000-limit analytics path is never called."""
    from .preflight import fetch_lead_cap

    class _ProviderWithCap:
        api_key = "k"

        def __init__(self):
            self.calls: list[int] = []
            self.analytics_called = False

        def lead_cap(self, incoming):
            self.calls.append(incoming)
            return {"held": 10, "limit": 30_000, "over": False}

        def campaign_analytics(self):
            self.analytics_called = True
            return [{"leads_count": 999_999}]

    p = _ProviderWithCap()
    result = fetch_lead_cap(p, incoming=10)
    check("CAP-1 result carries provider.lead_cap's dict plus source", result,
          {"held": 10, "limit": 30_000, "over": False, "source": "provider.lead_cap"})
    check("CAP-1 called provider.lead_cap(incoming)", p.calls, [10])
    check("CAP-1 the analytics path is never used", p.analytics_called, False)


def test_cap2_lead_cap_falls_back_to_analytics_when_no_lead_cap() -> None:
    """CAP-2: a fake with no `lead_cap` at all — the analytics path still
    runs, unchanged, and reports `source == "analytics"`."""
    from .preflight import fetch_lead_cap

    class _ProviderNoCap:
        api_key = "k"

        def campaign_analytics(self):
            return [{"leads_count": 100}, {"leads_count": 50}]

    result = fetch_lead_cap(_ProviderNoCap(), incoming=1)
    check("CAP-2 source is analytics", result["source"], "analytics")
    check("CAP-2 held sums leads_count", result["held"], 150)


def test_cap3_lead_cap_none_from_provider_means_uncapped_not_analytics_fallback() -> None:
    """CAP-3: a provider WITH `lead_cap` that cleanly returns `None`
    (Smartlead's own "Unlimited Smart" answer, `SMARTLEAD_LEAD_CAP <= 0`)
    must come back as `None` — never fall through to the analytics path
    and get judged against Instantly's unrelated `WORKSPACE_LEAD_CAP`
    (review fix, 2026-09-16)."""
    from .preflight import fetch_lead_cap

    class _ProviderUnlimited:
        api_key = "k"

        def __init__(self):
            self.analytics_called = False

        def lead_cap(self, incoming):
            return None

        def campaign_analytics(self):
            self.analytics_called = True
            return [{"leads_count": 999_999}]

    p = _ProviderUnlimited()
    check("CAP-3 result is None, not an analytics dict", fetch_lead_cap(p, incoming=10), None)
    check("CAP-3 the analytics path is never used", p.analytics_called, False)


def test_cap4_lead_cap_runtime_error_still_falls_back_to_analytics() -> None:
    """CAP-4: a provider WITH `lead_cap` that RAISES (a transient read
    failure) is a different case from a clean `None` — this one still
    falls through to the analytics path, unchanged from before."""
    from .preflight import fetch_lead_cap

    class _ProviderFlaky:
        api_key = "k"

        def lead_cap(self, incoming):
            raise RuntimeError("smartlead outage")

        def campaign_analytics(self):
            return [{"leads_count": 100}]

    result = fetch_lead_cap(_ProviderFlaky(), incoming=1)
    check("CAP-4 falls back to analytics on a raise", result["source"], "analytics")


def test_cap5_lead_cap_normalises_a_legacy_provider_shape() -> None:
    """CAP-5 (review fix, 2026-09-16): `InstantlyProvider.lead_cap` still
    returns its pre-WP15 shape (`limit`/`used`/`incoming`/`would_exceed`) —
    `instantly.py` is outside this package's file list, so this proves the
    fix lives in `fetch_lead_cap` instead: a legacy-shaped dict (no `over`
    key) is translated into the current shape before `judge_batch` ever
    sees it, rather than the cap gate silently reading `None` for `over`
    (a genuinely over-cap batch admitted regardless) and, on the run where
    it did fire, `KeyError`-ing on the missing `held`/`free` inside
    `judge_batch`'s own refusal string. Reproduces the exact live call from
    the finding."""
    from .preflight import fetch_lead_cap, judge_batch, Gates
    from datetime import date

    class _ProviderLegacyShape:
        api_key = "fake"

        def lead_cap(self, incoming):
            used = 24_500
            limit = 25_000
            return {"limit": limit, "used": used, "incoming": incoming,
                    "would_exceed": used + incoming > limit}

    result = fetch_lead_cap(_ProviderLegacyShape(), incoming=600)
    check("CAP-5 legacy shape translated: over is True, not missing",
          result["over"], True)
    check("CAP-5 legacy shape translated: held/free present",
          (result["held"], result["free"]), (24_500, 500))
    check("CAP-5 source is still provider.lead_cap",
          result["source"], "provider.lead_cap")

    class _FakeLead:
        def __init__(self, record_id, email):
            self.record_id, self.email = record_id, email
            self.company, self.person, self.blocked = None, {}, False

    gates = Gates(today=date(2026, 9, 16), lead_cap=result)
    out = judge_batch([_FakeLead("r1", "a@x.example")], icp=None, membership=None, gates=gates)
    check("CAP-5 judge_batch refuses the whole batch, no KeyError",
          out["failures"][0]["code"], "lead_cap")


def test_attio_batches() -> None:
    from .attio import Attio

    a = Attio(api_key="t", dry_run=True)
    calls: list = []

    def fake(method, path, body=None, retries=5):
        calls.append((method, path, body))
        data = []
        for clause in (body.get("filter") or {}).get("$or") or []:
            if "record_id" in clause:
                data.append({"id": {"record_id": clause["record_id"]["$eq"]}})
            else:
                data.append({"id": {"record_id": "enr-" + clause["person"]["target_record_id"]}})
        return {"data": data}
    a._request = fake

    out = a.by_ids("people", [f"r-{i}" for i in range(250)])
    # `record_id $in` is rejected at 200 values; `$or` of `$eq` clauses is not.
    check("by_ids chunks", [len(b["filter"]["$or"]) for _, _, b in calls], [100, 100, 50])
    check("by_ids clause shape", calls[0][2]["filter"]["$or"][0], {"record_id": {"$eq": "r-0"}})
    check("by_ids path", {(m, p) for m, p, _ in calls}, {("POST", "/objects/people/records/query")})
    check("by_ids keyed by id", (len(out), out["r-249"]["id"]["record_id"]), (250, "r-249"))
    calls.clear()
    check("by_ids empty, no request", (a.by_ids("people", []), calls), ({}, []))
    a.by_ids("companies", ["c-1", None, "c-1", ""])
    check("by_ids dedupes and drops blanks", [b["filter"]["$or"] for _, _, b in calls],
          [[{"record_id": {"$eq": "c-1"}}]])

    calls.clear()
    rows = a.referencing("campaign_enrollments", "person", [f"p-{i}" for i in range(150)])
    check("referencing chunks", [len(b["filter"]["$or"]) for _, _, b in calls], [100, 50])
    check("referencing clause shape", calls[0][2]["filter"]["$or"][0],
          {"person": {"target_object": "people", "target_record_id": "p-0"}})
    check("referencing path", {p for _, p, _ in calls}, {"/objects/campaign_enrollments/records/query"})
    check("referencing concatenates", len(rows), 150)
    calls.clear()
    check("referencing empty, no request", (a.referencing("campaign_enrollments", "person", []), calls),
          ([], []))



def test_attio_query_drops_a_record_repeated_across_pages() -> None:
    """Offset pages shift when records are created mid-read (10-13): the
    record at the page boundary comes back on the next page too."""
    from .attio import Attio

    a = Attio(api_key="k", dry_run=True)
    pages = [[{"id": {"record_id": f"r{i}"}} for i in range(3)],
             [{"id": {"record_id": "r2"}}, {"id": {"record_id": "r3"}}]]
    a._request = lambda method, path, body=None, retries=5: {"data": pages[body["offset"] // 3]}
    out = a.query("people", limit=3)
    check("each record once", [Attio.record_id(r) for r in out], ["r0", "r1", "r2", "r3"])


@contextlib.contextmanager
def _patched_transport(urlopen, uniform=None):
    """Swap `urllib.request.urlopen` and (optionally) `random.uniform` for the
    duration of a real `Attio._request` call, restoring both after. These are
    stdlib names, not ingest-module names, so `_swap()` (which only knows how
    to set attributes on one of our own modules) doesn't fit here."""
    import random as random_mod
    import urllib.request as urllib_request_mod

    real_urlopen = urllib_request_mod.urlopen
    real_uniform = random_mod.uniform
    urllib_request_mod.urlopen = urlopen
    if uniform is not None:
        random_mod.uniform = uniform
    try:
        yield
    finally:
        urllib_request_mod.urlopen = real_urlopen
        random_mod.uniform = real_uniform


def test_attio_retry_429_then_success() -> None:
    """429 x3 then success: the call returns the body and backs off three
    times, once per failed attempt, never after the attempt that succeeds."""
    import io
    import time
    import urllib.error

    attempts = {"n": 0}

    def fake_urlopen(req, timeout=None):
        attempts["n"] += 1
        if attempts["n"] <= 3:
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)
        return io.BytesIO(b'{"ok": true}')

    sleeps: list[float] = []
    real_sleep = time.sleep
    time.sleep = lambda s: sleeps.append(s)
    try:
        # random.uniform pinned to its upper bound (1.5) so the three sleeps
        # are an exact, checkable sequence rather than "somewhere in range" —
        # the formula itself (min(30, 2**attempt) * uniform(0.5, 1.5)) is
        # exercised for real, only the dice are loaded.
        with _patched_transport(fake_urlopen, uniform=lambda lo, hi: hi):
            from .attio import Attio
            a = Attio(api_key="k", dry_run=True)
            out = a._request("GET", "/objects/people/records/query")
    finally:
        time.sleep = real_sleep

    check("429 x3 then success: returns the decoded body", out, {"ok": True})
    check("429 x3 then success: four urlopen calls (3 failed + 1 ok)", attempts["n"], 4)
    check("429 x3 then success: backs off exactly three times", len(sleeps), 3)
    check("429 x3 then success: full-jitter upper bound per attempt (2**attempt * 1.5)",
          sleeps, [1.5, 3.0, 6.0])


@contextlib.contextmanager
def _attio_env(**kv):
    """ATTIO_RETRIES / ATTIO_MAX_WAIT_S for one Attio() construction (None removes)."""
    old = {k: os.environ.get(k) for k in kv}
    for k, v in kv.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_attio_retry_after_honoured() -> None:
    """A 429 with a Retry-After header is Attio telling us the wait, and it
    wins over the jittered guess — capped at 60s so a huge value can't stall
    a batch, and never past the call's total wait budget (30 s by default,
    the Lambdas' bound; the batch CLIs set ATTIO_MAX_WAIT_S=150)."""
    import io
    import time
    import urllib.error

    for header, want_sleep, budget in (("5", 5.0, None), ("120", 60.0, "150"), ("120", 30.0, None)):
        attempts = {"n": 0}

        def fake_urlopen(req, timeout=None, header=header):
            attempts["n"] += 1
            if attempts["n"] == 1:
                raise urllib.error.HTTPError(
                    req.full_url, 429, "Too Many Requests", {"Retry-After": header}, None)
            return io.BytesIO(b'{"ok": true}')

        sleeps: list[float] = []
        real_sleep = time.sleep
        time.sleep = lambda s: sleeps.append(s)
        try:
            # uniform pinned low: the jitter Attio's wait gets on top (2026-10-16)
            # adds nothing, so the honoured wait itself is what's checked here
            # (test_bank_attio checks the jitter's range).
            with _patched_transport(fake_urlopen, uniform=lambda lo, hi: lo), \
                    _attio_env(ATTIO_RETRIES=None, ATTIO_MAX_WAIT_S=budget):
                from .attio import Attio
                a = Attio(api_key="k", dry_run=True)
                a._request("GET", "/objects/people/records/query")
        finally:
            time.sleep = real_sleep
        check(f"Retry-After {header!r} honoured (60s cap, budget {budget or 'default 30'})", sleeps, [want_sleep])


def test_attio_retries_exhausted_raises_after_eight_attempts() -> None:
    """The default stays 5 attempts inside a 30 s sleep budget: the Lambdas
    (webhook inline, reply agent at a 300 s timeout) must fail with a
    catchable AttioError, not be killed. The batch CLIs opt into 8 attempts
    and 150 s through the environment (batch-cursor's batch.env()); a budget
    spent early stops the retries. Never a sleep after the last attempt."""
    import time
    import urllib.error

    for env_, want_attempts, want_sleeps in (
            ({"ATTIO_RETRIES": None, "ATTIO_MAX_WAIT_S": None}, 5, [1.0, 2.0, 4.0, 8.0]),
            ({"ATTIO_RETRIES": "8", "ATTIO_MAX_WAIT_S": "150"}, 8, [1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0]),
            ({"ATTIO_RETRIES": "8", "ATTIO_MAX_WAIT_S": None}, 6, [1.0, 2.0, 4.0, 8.0, 15.0])):
        attempts = {"n": 0}

        def fake_urlopen(req, timeout=None):
            attempts["n"] += 1
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)

        sleeps: list[float] = []
        real_sleep = time.sleep
        time.sleep = lambda s: sleeps.append(s)
        tag = f"retries {env_['ATTIO_RETRIES'] or 'default'}, budget {env_['ATTIO_MAX_WAIT_S'] or 'default'}"
        try:
            with _patched_transport(fake_urlopen, uniform=lambda lo, hi: 1.0), _attio_env(**env_):
                from .attio import Attio, AttioError
                a = Attio(api_key="k", dry_run=True)
                try:
                    a._request("GET", "/objects/people/records/query")
                    check(f"{tag}: exhausted retries raise", "no raise", "AttioError")
                except AttioError as e:
                    check(f"{tag}: message names the attempt count",
                          f"failed after {want_attempts} attempts" in str(e), True)
        finally:
            time.sleep = real_sleep
        check(f"{tag}: attempts", attempts["n"], want_attempts)
        check(f"{tag}: sleeps (none after the last attempt)", sleeps, want_sleeps)


def test_attio_400_raises_immediately_no_sleep() -> None:
    """A 4xx other than 429 means we sent something wrong; retrying just
    sends it wrong again, so it raises on the first attempt with no sleep."""
    import time
    import urllib.error

    attempts = {"n": 0}

    def fake_urlopen(req, timeout=None):
        attempts["n"] += 1
        raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {}, None)

    sleeps: list[float] = []
    real_sleep = time.sleep
    time.sleep = lambda s: sleeps.append(s)
    try:
        with _patched_transport(fake_urlopen):
            from .attio import Attio, AttioError
            a = Attio(api_key="k", dry_run=True)
            try:
                a._request("GET", "/objects/people/records/query")
                check("400 raises", "no raise", "AttioError")
            except AttioError as e:
                check("400: raises with the status in the message", "400" in str(e), True)
    finally:
        time.sleep = real_sleep
    check("400: exactly one attempt, no retry", attempts["n"], 1)
    check("400: never slept", sleeps, [])

def test_preload_threshold() -> None:
    from .resolve import PRELOAD_THRESHOLD, should_preload

    check("threshold", PRELOAD_THRESHOLD, 200)
    for n, want in ((0, False), (10, False), (199, False), (200, True), (2000, True)):
        check(f"should_preload({n})", should_preload(n), want)


def test_resolver_live_paths() -> None:
    """Under the threshold nothing preloads, so the two live paths that used
    to hide a full read (fuzzy name tier) or a redundant call (variant walk)
    have to be as small as they look."""
    from .resolve import PEOPLE, Resolver

    def rec(rid, full):
        first, _, last = full.partition(" ")
        return {"id": {"record_id": rid},
                "values": {"name": [{"first_name": first, "last_name": last, "full_name": full}]}}
    people = [rec("js", "John Smith"), rec("jss", "John Smithson"),
              rec("ab", "Ann Bell"), rec("ab2", "Ann Bell")]

    class FakeAttio:
        def __init__(self):
            self.queries: list = []
            self.lookups: list = []

        def query(self, obj, filter=None, limit=500):
            self.queries.append((obj, filter, limit))
            needle = filter["name"]["full_name"]["$contains"]
            return [r for r in people if needle in r["values"]["name"][0]["full_name"].lower()]

        def resolve_by(self, obj, attribute, value):
            self.lookups.append((obj, attribute, value))
            return None

        def _request(self, *a, **k):
            raise AssertionError("no raw requests on the live resolver paths")

    # THE HIDDEN READ: the fuzzy tier used to page all of people on first use,
    # even for a 10-row file. Now one $contains query per distinct name.
    a = FakeAttio()
    r = Resolver(a)
    got = r._person_by_name_domain("John Smith", "x.com")
    check("fuzzy: exact key wins over the substring hit", got["id"]["record_id"], "js")
    check("fuzzy: one narrowed query",
          a.queries, [(PEOPLE, {"name": {"full_name": {"$contains": "john smith"}}}, 100)])
    r._person_by_name_domain("John Smith", "x.com")
    check("fuzzy: hit cached", len(a.queries), 1)
    check("fuzzy: unknown name is None", r._person_by_name_domain("Nobody Here", "x.com"), None)
    r._person_by_name_domain("Nobody Here", "x.com")
    check("fuzzy: miss cached too", len(a.queries), 2)
    check("fuzzy: longer name resolves on its own",
          r._person_by_name_domain("John Smithson", "x.com")["id"]["record_id"], "jss")
    check("fuzzy: two people with one name is None", r._person_by_name_domain("Ann Bell", "x.com"), None)
    pre = Resolver(FakeAttio())
    pre.preloaded, pre._people_by_key = True, {"john smith": [people[0]]}
    check("fuzzy: preloaded is a dict hit",
          (pre._person_by_name_domain("John Smith", "x.com")["id"]["record_id"], pre.attio.queries),
          ("js", []))

    # THE REDUNDANT CALL: the variant walk re-asked for the canonical URL that
    # had just missed. 3 calls now, not 4, same answer.
    from .normalize import linkedin_variants
    a = FakeAttio()
    r = Resolver(a)
    url = "https://www.linkedin.com/in/foo"
    check("variants: canonical miss", (r._person_by_linkedin(url), a.lookups),
          (None, [(PEOPLE, "linkedin", url)]))
    a.lookups.clear()
    r._person_by_linkedin(url, try_variants=True)
    check("variants: three alternates, canonical skipped",
          [v for _, _, v in a.lookups], linkedin_variants(url)[1:])
    a.lookups.clear()
    r._person_by_linkedin(url, try_variants=True)
    check("variants: widened miss cached", a.lookups, [])
    pre = Resolver(FakeAttio())
    pre.preloaded = True
    pre._person_by_linkedin(url)
    pre._person_by_linkedin(url, try_variants=True)
    check("variants: preloaded issues no calls", pre.attio.lookups, [])


def test_resolver_linkedin_case() -> None:
    """A member id now keeps its case (`clean_linkedin`), but Attio still
    holds the lowercased spellings written before 2026-10-09. The same
    person in either case must resolve to the one record, preloaded and
    live, or every re-ingest of those people creates a duplicate."""
    from .resolve import COMPANIES, PEOPLE, Resolver

    cased = "https://www.linkedin.com/in/ACwAAAjK4lMBMvlmGNm9V_2PFLQmGXYJFaR21uA"
    lower = cased.lower()

    def person(rid, url):
        return {"id": {"record_id": rid}, "values": {"linkedin": [{"value": url}]}}

    class FakeAttio:
        """Attio's `linkedin` filter ignores case (checked live 2026-10-09:
        shorthand, `$eq` and `$contains` all matched an uppercased id)."""
        def __init__(self, people):
            self.people = people
            self.lookups: list = []

        def query(self, obj, filter=None, limit=500):
            return list(self.people) if obj == PEOPLE else []

        def resolve_by(self, obj, attribute, value):
            self.lookups.append(value)
            return next((p for p in self.people
                         if Attio.value(p, attribute).lower() == value.lower()), None)

    from .attio import Attio

    # Preloaded: stored lowercase, incoming with its case, and the reverse.
    for stored, incoming, label in ((lower, cased, "stored lowercase, incoming cased"),
                                    (cased, lower, "stored cased, incoming lowercase")):
        a = FakeAttio([person("p-1", stored)])
        r = Resolver(a)
        r.preload()
        got = r.person(linkedin=incoming)
        check(f"preloaded, {label}: same person, by linkedin",
              (Attio.record_id(got.record) if got.record else None, got.matched_by),
              ("p-1", "linkedin"))
        check(f"preloaded, {label}: canonical key, no variant walk",
              (r.stats.get("matched_linkedin"), r.stats.get("matched_linkedin_variant")), (1, None))
        check(f"preloaded, {label}: no live call", a.lookups, [])

    # Live: one query with the id as given, Attio matches it case-insensitively.
    a = FakeAttio([person("p-1", lower)])
    r = Resolver(a)
    got = r.person(linkedin=cased)
    check("live, stored lowercase, incoming cased: same person",
          (got.record and Attio.record_id(got.record), got.matched_by), ("p-1", "linkedin"))
    check("live: the id goes to Attio with its case, once", a.lookups, [cased])
    r.person(linkedin=lower)
    check("live: the other spelling is a cache hit", a.lookups, [cased])

    # A record created this run is remembered under the case-free key too.
    a = FakeAttio([])
    r = Resolver(a)
    r.remember_person(cased, None, person("p-new", cased))
    check("remembered person found by the lowercase spelling",
          (r.person(linkedin=lower).record or {}).get("id"), {"record_id": "p-new"})
    check("remembered: no live call", a.lookups, [])


def test_resolver_company_of() -> None:
    """Tier 2 (a matched person's employer) must answer the same preloaded and
    live. THE BUG: the preloaded index was built from domains only, so an
    employer with no domain was found live (GET) and missed preloaded: the
    same row linked under 200 rows and created a duplicate company at 200+."""
    from .resolve import Resolver

    nodomain = {"id": {"record_id": "c-nd"}, "values": {"name": [{"value": "No Domain LLC"}]}}
    withdomain = {"id": {"record_id": "c-wd"}, "values": {"domains": [{"domain": "wd.com"}]}}
    person = {"id": {"record_id": "p-1"},
              "values": {"company": [{"target_record_id": "c-nd"}]}}

    class FakeAttio:
        def __init__(self):
            self.gets: list = []

        def query(self, obj, filter=None, limit=500):
            return [withdomain, nodomain] if obj == "companies" else []

        def _request(self, method, path, body=None):
            self.gets.append((method, path))
            return {"data": nodomain if path.endswith("/c-nd") else None}

    pre = Resolver(FakeAttio())
    pre.preload()
    live = Resolver(FakeAttio())
    check("company_of agrees preloaded vs live",
          (pre.company_of(person), live.company_of(person)), (nodomain, nodomain))
    check("preloaded: no fetch", pre.attio.gets, [])
    check("live: one fetch, then cached",
          (live.company_of(person), live.attio.gets),
          (nodomain, [("GET", "/objects/companies/records/c-nd")]))
    check("domain index unchanged", pre.company("wd.com").record, withdomain)
    check("preloaded: unknown id is None",
          pre.company_of({"values": {"company": [{"target_record_id": "c-gone"}]}}), None)


def test_writer_names() -> None:
    """Station 5 with a fake Attio. THE BUG: the name components were sent
    through merge() (PUT) on the update path, which Attio accepts and
    silently ignores, so --overwrite counted a no-op as people_updated and
    never corrected a "Mitch Walters" first_name. Components go by PATCH."""
    from .normalize import Row
    from .write import Writer

    class FakeAttio:
        dry_run = False

        def __init__(self):
            self.calls: list = []

        def create(self, obj, values):
            self.calls.append(("create", values))
            return {"data": {"id": {"record_id": "p-new"}, "values": {}}}

        def merge(self, obj, rid, values):
            self.calls.append(("PUT", values))

        def append_multiselect(self, obj, rid, values):
            self.calls.append(("PATCH", values))

    class FakeResolver:
        def remember_person(self, *a): pass
        def remember_company(self, *a): pass

    components = [{"first_name": "Mitch", "last_name": "Walters", "full_name": "Mitch Walters"}]

    def row(record=None, name="Mitch Walters", first="Mitch", last="Walters", **kw):
        # A Verified email keeps `bench_decision` at (False, "") — never
        # written (write.py never sends `bench: False`) — so these payload
        # assertions stay exactly what they were testing: the name-PATCH
        # mechanics, not the bench flag this fixture has nothing to do with.
        kw.setdefault("email_verification", "Verified")
        return Row(source_index=1, raw={}, name=name, first_name=first, last_name=last,
                   email="mitch@x.com", person_record=record, **kw)

    def writer(overwrite=False):
        a = FakeAttio()
        return a, Writer(a, FakeResolver(), source_batch="", overwrite=overwrite)

    existing = {"id": {"record_id": "p-1"}, "values": {
        "name": [{"first_name": "Mitch Walters", "last_name": "", "full_name": "Mitch Walters"}],
        "email_addresses": [{"email_address": "mitch@x.com"}]}}

    # Every row() below carries `email_verification="Verified"` (the
    # kw.setdefault above), so `write_person` legitimately proposes it too
    # (write.py: "if getattr(row, 'email_verification', None): proposed[...]
    # = ..."). On a create it rides in the create payload; on a blank-field
    # update it's a genuine merge-safe FILL (the fixture people below never
    # already carry the field) and shows up as its own PUT alongside
    # whatever the name-PATCH mechanics under test actually produce — that
    # PUT is the correct new behaviour, not noise this test should hide.

    a, w = writer()
    w.write_person(row(), None)
    check("create sends the components",
          a.calls, [("create", {"name": components, "email_addresses": ["mitch@x.com"],
                                "email_verification": "Verified"})])
    check("create counted", w.stats.people_created, 1)

    a, w = writer(overwrite=True)
    w.write_person(row(existing), None)
    check("overwrite patches the name, never PUTs it (email_verification "
          "fills separately)",
          a.calls, [("PUT", {"email_verification": "Verified"}),
                    ("PATCH", {"name": components})])
    check("overwrite counted as an update",
          (w.stats.people_updated, w.stats.people_unchanged), (1, 0))

    a, w = writer()
    w.write_person(row(existing), None)
    check("merge-safe: existing name untouched (email_verification "
          "legitimately fills, blank on `existing`)",
          (a.calls, w.stats.people_unchanged),
          ([("PUT", {"email_verification": "Verified"})], 0))

    blank = {"id": {"record_id": "p-2"},
             "values": {"email_addresses": [{"email_address": "mitch@x.com"}]}}
    a, w = writer()
    w.write_person(row(blank), None)
    check("blank name filled by PATCH",
          a.calls, [("PUT", {"email_verification": "Verified"}),
                    ("PATCH", {"name": components})])

    a, w = writer(overwrite=True)
    w.write_person(row(existing, job_title="Owner"), None)
    check("other fields still PUT, name PATCHed",
          a.calls, [("PUT", {"job_title": "Owner", "email_verification": "Verified"}),
                    ("PATCH", {"name": components})])
    check("one update per person, not per write", w.stats.people_updated, 1)

    a, w = writer(overwrite=True)
    w.write_person(row(existing, name="Cher", first="Cher", last=""), None)
    check("single-token name has no components, goes by PUT",
          a.calls, [("PUT", {"name": "Cher", "email_verification": "Verified"})])


def test_preflight_cli() -> None:
    """preflight.main() in both branches. The two missing-key exits must be
    JSON plus exit 2, never a traceback (the Attio one was)."""
    import io
    import json
    import os
    from . import dispatch, preflight

    def campaign(cid, token):
        return _campaign(id=cid, name=f"Podcast/l4/owner/11-250/{token}")

    def run(argv):
        out = io.StringIO()
        # `preflight.main()` resolves `SENDING_PROVIDER` for real (WP10); an
        # ambient `SENDING_PROVIDER=smartlead` in the caller's shell — this
        # unit's own acceptance run sets exactly that — must never bypass
        # the `_swap(preflight, Instantly=...)` test doubles this test uses.
        with _env_without("SENDING_PROVIDER"), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            rc = preflight.main(argv)
        return rc, json.loads(out.getvalue())

    keys = ("INSTANTLY_API_KEY", "ATTIO_API_KEY")
    saved = {k: os.environ.get(k) for k in keys}

    def env(**vals):
        for k in keys:
            os.environ.pop(k, None)
        os.environ.update(vals)
    try:
        env()
        rc, rep = run(["cid-a"])
        check("cli: no instantly key", (rc, rep["ok"], rep["error"]),
              (2, False, "INSTANTLY_API_KEY not set"))
        env(INSTANTLY_API_KEY="k")
        with _json_file({"s": ["cid-a"]}) as path:
            rc, rep = run(["--routing", path])
        check("cli: no attio key is the same shape",
              (rc, rep["ok"], "ATTIO_API_KEY" in rep["error"]), (2, False, True))
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    inst = _FakeInstantly({"cid-a": campaign("cid-a", "podcast-invite"),
                           "cid-b": campaign("cid-b", "advisor-invite")})
    inst._campaigns["cid-b"]["status"] = 3
    with _swap(preflight, Instantly=lambda *a, **k: inst):
        rc, rep = run(["cid-a"])
        check("cli: campaign branch passes", (rc, rep["ok"], "skipped" in rep["leads"]),
              (0, True, True))
        rc, rep = run(["cid-a", "cid-b", "cid-a"])
        check("cli: campaign branch fails on the completed campaign",
              (rc, rep["ok"], sorted(rep["campaigns"])), (1, False, ["cid-a", "cid-b"]))

    four = [_person("p-1", "Dana", "Whitfield", "1@x1.com", company="c-1"),
            _person("p-2", "Eli", "Stone", "2@x2.com", company="c-2")]
    cos = [_company("c-1"), _company("c-2")]
    key = dispatch.segment_key(four[0], cos[0])[0]
    attio = _FakeAttio(four, cos)
    with _swap(preflight, Instantly=lambda *a, **k: inst, Attio=_attio_class(attio)), \
            _swap(dispatch, load_icp=lambda: _ICP), _json_file({key: ["cid-a"]}) as path:
        rc, rep = run(["--routing", path])
        check("cli: routing branch checks the leads",
              (rc, rep["ok"], rep["leads"]["checked"], rep["leads"]["failures"]), (0, True, 2, []))
        check("cli: routing branch is read-only", attio.log, [])
        rc, rep = run(["--routing", path, "cid-b"])
        check("cli: extra campaign id judged too",
              (rc, sorted(rep["campaigns"]), rep["campaigns"]["cid-b"]["ok"]),
              (1, ["cid-a", "cid-b"], False))

# ----------------------------------------------------------- ledger fixtures
#
# WP1's law (context/process/e2e-tests.md): every station accounts for its
# rows through the ledger, one fixture row per closed reason. These tests
# drive the real station helpers `pipeline.run_pipeline` and
# `dispatch.Dispatcher.execute` use, so a fixture here and a real run can
# never disagree about what a code means.


class _FakeLawAttio:
    """One fake Attio for the screen/write/queue station fixtures: serves
    the enrollment rows a Screener asks for, records every create/merge a
    Writer makes, and serves a Campaign queue list for a Queue. No network,
    no ATTIO_API_KEY. `fail_domain` makes a company create raise
    (`write:failed`'s fixture); `fail_all_queue_entries` makes a queue-entry
    POST raise (`queue:failed`'s fixture).

    `account_people`/`account_enrollments` back `referencing()` — the two
    reads `screen._account_view` makes to compute an account's sweep state
    (account_state.py). Keyed by company record id; a company with no entry
    in either dict reads as a clean, history-free account (both lists
    empty), so every pre-WP4 fixture that never mentions an account keeps
    its old shape. Injected as whole dicts, not per-call, because a single
    `_FakeLawAttio` instance can back several distinct company fixtures at
    once (`test_ledger_finder_stations` keys one instance by
    `company_domain`).
    """

    def __init__(self, *, dry_run=True, enrollments=(), already_queued=(),
                fail_domain=None, fail_all_queue_entries=False,
                account_people=None, account_enrollments=None):
        self.dry_run = dry_run
        self.writes_skipped = 0
        self._enrollments = list(enrollments)
        self._queued = set(already_queued)
        self.fail_domain = fail_domain
        self.fail_all_queue_entries = fail_all_queue_entries
        self.account_people = account_people or {}
        self.account_enrollments = account_enrollments or {}
        self._next_id = 1
        self._list_id = "QL"
        self.created: list = []
        self.merged: list = []

    def query(self, obj, filter=None, limit=500):
        return list(self._enrollments) if obj == "campaign_enrollments" else []

    def referencing(self, obj, attribute, ids, target_object="people"):
        """Mirrors `Attio.referencing`'s shape closely enough for the two
        calls `screen._account_view` makes: every record across `ids`
        pointing at `attribute` on `target_object`, for `obj`. Only
        `obj in ("people", "campaign_enrollments")` are ever asked for here
        (the two lanes `account_state.account_view` needs); anything else
        is an empty read rather than a raise, so a caller that broadens its
        query later doesn't crash a fixture that never anticipated it."""
        source = self.account_people if obj == "people" else (
            self.account_enrollments if obj == "campaign_enrollments" else {})
        out: list[dict] = []
        for cid in ids:
            out.extend(source.get(cid, []))
        return out

    def create(self, obj, values):
        if obj == "companies" and self.fail_domain and \
                values.get("domains") == [self.fail_domain]:
            raise RuntimeError("attio create failed: simulated")
        rid = f"fx-{self._next_id}"
        self._next_id += 1
        self.created.append((obj, values))
        return {"data": {"id": {"record_id": rid}, "values": {}}}

    def merge(self, obj, rid, values):
        self.merged.append((obj, rid, values))

    def append_multiselect(self, obj, rid, values):
        self.merged.append((obj, rid, values))

    def _request(self, method, path, body=None):
        if method == "GET" and path == "/lists":
            return {"data": [{"api_slug": "campaign_queue",
                              "id": {"list_id": self._list_id}}]}
        if method == "POST" and path == f"/lists/{self._list_id}/entries/query":
            return {"data": [{"parent_record_id": pid} for pid in self._queued]}
        if method == "POST" and path == f"/lists/{self._list_id}/entries":
            if self.fail_all_queue_entries:
                raise RuntimeError("queue entry create failed: simulated")
            self._queued.add(body["data"]["parent_record_id"])
            return {"data": {}}
        raise AssertionError(f"unexpected {method} {path}")


class _NoopResolver:
    """Writer only calls these to teach the resolver about a fresh record;
    the ledger fixtures never re-resolve, so both are no-ops."""
    def remember_company(self, domain, record): pass
    def remember_person(self, linkedin, email, record): pass


def _law_row(idx, **kw):
    # Verified by default: these fixtures predate the bench/no-verified-email
    # rule and mean to land wherever they always landed (queued, already
    # present, failed, ...) unless a case is explicitly ABOUT the bench rule,
    # which passes its own `email_verification` (or none, or a bad email) to
    # override this.
    defaults = dict(source_index=idx, raw={}, name="Test Person",
                    first_name="Test", last_name="Person",
                    email_verification="Verified")
    defaults.update(kw)
    return Row(**defaults)


def _by_reason(stage) -> dict:
    """{reason: [row ids]} from a live `Stage` object's private `_stopped`
    list — the same private-attribute access `test_ledger.py` already uses."""
    out: dict = {}
    for s in stage._stopped:
        out.setdefault(s.reason, []).append(s.id)
    return out


def _stop_detail(stage, rid: str) -> str | None:
    """The `detail` string a specific row was stopped with, or None if it
    wasn't stopped on this stage — used to prove a value (a contact_status,
    a raised exception's message) survives into the report, not just the
    reason code."""
    for s in stage._stopped:
        if s.id == rid:
            return s.detail
    return None


def _by_flag(stage) -> dict:
    """{reason: [row ids]} from a live `Stage` object's private `_flags`
    list — the flag-side mirror of `_by_reason`, for the screen stage, which
    now only ever flags (2026-09-15: screen annotates, it never stops)."""
    out: dict = {}
    for s in stage._flags:
        out.setdefault(s.reason, []).append(s.id)
    return out


def _flag_detail(stage, rid: str) -> str | None:
    """The `detail` string a specific row was FLAGGED with, or None if it
    carries no flag with a detail on this stage — the flag-side mirror of
    `_stop_detail`."""
    for s in stage._flags:
        if s.id == rid:
            return s.detail
    return None


def _stops_by_row(led) -> dict[str, list[str]]:
    """row id -> the stage names that stopped it, across every stage this
    ledger has. THIS IS THE REGRESSION TEST FOR THE WHOLE FIX (2026-09-15):
    before it, a suppressed row was stopped at `screen` AND passed at
    `write` (never itself a double-stop, but it meant the same row appeared
    in two stages of the funnel — one row, two "terminal" outcomes). Now
    every row must have at most one stage that stopped it, full stop — the
    ledger law's `arrived = passed + stopped`, held not just per stage but
    per row across the whole run."""
    out: dict[str, list[str]] = {}
    for stage in led._stages.values():
        for s in stage._stopped:
            out.setdefault(s.id, []).append(stage.name)
    return out


def _run_station(led, screener, writer, queue, row, *, person=None, company=None,
                 queue_enabled=True):
    """One row through screen -> write -> queue, in the exact order and with
    the exact bookkeeping `pipeline.run_pipeline`'s Pass 2 loop uses.
    `person`/`company` are the PRE-write records the screener judges (None
    for a brand-new row — screening happens before writing).

    Mirrors `pipeline.run_pipeline`'s `queue_person` guard: a conflicting-
    identity row's `row.person_record` is only the unconfirmed candidate
    `Writer.write_person` just declined to write, so it must never be the
    fallback handed to the queue."""
    from . import pipeline

    verdict = screener.screen(person, company, row)
    written_company, written_person = writer.write_row(row)
    write_error = writer.last_error
    queue_person = None if row.review_reason else (written_person or row.person_record)
    outcome = None
    if queue_enabled:
        outcome = queue.add_outcome(queue_person,
                                    written_company or row.company_record,
                                    verdict, row)
    queue_error = (queue.stats.failures[-1]
                  if queue_enabled and outcome == "failed" and queue.stats.failures
                  else None)
    pipeline.ledger_row(led, row, verdict, written_company or row.company_record,
                        queue_person, outcome,
                        write_error=write_error, queue_enabled=queue_enabled,
                        queue_error=queue_error)
    return verdict, written_company, written_person, outcome


def _account_view_fixture(state: str, **overrides):
    """A canned `account_state.AccountView`, for injecting into
    `Screener(account_views=...)` rather than reconstructing it from raw
    enrollment/people rows. account_state.py has its own full precedence
    suite (`test_account_state.py`) — this is for exercising screen.py's OWN
    branching (`SCREEN_ACCOUNT_PRECEDENCE`, the elif chain, the
    `bench_reason` write) in isolation, which is exactly what the injection
    point on `Screener.__init__` exists for.

    `slice_active`/`account_cap` need an 'Available' view that ALSO carries
    active people — a combination `account_state.account_view` itself can
    never produce (any non-empty `active_person_ids` makes the real function
    return 'In sequence', never 'Available'), so those two codes are only
    reachable through this direct construction, not through a from-scratch
    Attio fixture. That's a property of `account_state.py`'s design, not a
    gap in this fixture. See `test_ledger_finder_stations`.
    """
    from . import account_state

    defaults = dict(next_sweep=None, reason=f"fixture: {state}",
                    active_person_ids=(), active_slices=(),
                    verified_people=1, catch_all_people=0,
                    last_send=None, sequence_end=None)
    defaults.update(overrides)
    return account_state.AccountView(state=state, **defaults)


def _screen_fixture_people():
    """One Attio-shaped person (plus company where relevant) per `screen`
    stop reason. Each is otherwise clean, so its ledger code is unambiguous.

    The seven account-level `screen:*` codes are deliberately NOT here —
    `test_ledger_ingest_stations` (which drives this fixture) proves the
    nine person-level codes this law-fixture CSV always has; the account
    codes get their own real-account fixtures in `test_ledger_finder_stations`
    instead, over the finder CSV path."""
    co_ok = _company("co-screen-ok", niche="Property Management", size="11-50")
    co_niche = _company("co-screen-niche", niche="Solar", size="11-50")
    co_size = _company("co-screen-size", niche="Property Management", size="1-10")

    p_niche = _person("p-gate-niche", "Nia", "Chen", "nia@screen.example")
    p_size = _person("p-gate-size", "Sam", "Diaz", "sam@screen.example")

    p_dnc = _person("p-screen-dnc", "Uma", "Reyes", "uma@screen.example")
    p_dnc["values"]["do_not_contact"] = [{"value": True}]

    p_status = _person("p-screen-status", "Vik", "Shah", "vik@screen.example")
    p_status["values"]["contact_status"] = [{"option": {"title": "Unsubscribed"}}]

    p_nochannel = _person("p-screen-nochannel", "Wes", "Kim", None)

    p_cooling = _person("p-screen-cooling", "Xan", "Osei", "xan@screen.example")
    p_cooling["values"]["next_eligible"] = [{"value": "2099-01-01"}]

    p_running = _person("p-screen-running", "Yee", "Park", "yee@screen.example")
    p_inplay = _person("p-screen-inplay", "Zed", "Nunez", "zed@screen.example")
    p_deal = _person("p-screen-deal", "Ana", "Voss", "ana@screen.example")
    p_deal["values"]["associated_deals"] = [{"target_record_id": "deal-1"}]

    enrollments = [
        {"id": {"record_id": "enr-running"}, "values": {
            "person": [{"target_record_id": "p-screen-running"}],
            "outcome": [{"option": {"title": "Active"}}],
            "instantly_campaign_id": [{"value": "cid-live-campaign"}]}},
        {"id": {"record_id": "enr-inplay"}, "values": {
            "person": [{"target_record_id": "p-screen-inplay"}],
            "outcome": [{"option": {"title": "Active"}}],
            "instantly_campaign_id": [{"value": "cid-not-running"}],
            "interest_status": [{"option": {"title": "Interested"}}]}},
    ]

    cases = [
        ("gate:niche", p_niche, co_niche),
        ("gate:size", p_size, co_size),
        ("screen:do_not_contact", p_dnc, co_ok),
        ("screen:contact_status", p_status, co_ok),
        ("screen:no_channel", p_nochannel, co_ok),
        ("screen:cooling_off", p_cooling, co_ok),
        ("screen:running_campaign", p_running, co_ok),
        ("screen:in_play", p_inplay, co_ok),
        ("screen:open_deal", p_deal, co_ok),
    ]
    return cases, enrollments


def _run_screen_fixtures(led, start_idx: int) -> tuple[int, dict]:
    from .queue import Queue
    from .screen import Screener
    from .write import Writer

    cases, enrollments = _screen_fixture_people()
    attio = _FakeLawAttio(enrollments=enrollments)
    screener = Screener(attio, running_campaign_ids={"cid-live-campaign"})
    writer = Writer(attio, _NoopResolver(), source_batch="law-fixture")
    queue = Queue(attio)

    idx = start_idx
    row_of: dict[str, str] = {}          # reason -> ledger row id, for detail checks
    for reason, person, company in cases:
        row = _law_row(idx, email=f"row{idx}@rows.example")
        _run_station(led, screener, writer, queue, row, person=person, company=company)
        row_of[reason] = row.ledger_id
        idx += 1
    return idx, row_of


def _run_write_and_queue_fixtures(led, start_idx: int, *,
                                  company_only_row, no_company_key_row) -> int:
    """`company_only_row` and `no_company_key_row` are the actual CSV rows 10
    and 11 (kept by `clean`, never synthesized here) — the law fixture drives
    the `write` reasons that come straight off a real company-only row, not a
    stand-in built by the test."""
    from . import pipeline
    from .queue import Queue
    from .screen import Screener
    from .write import Writer

    idx = start_idx

    # write:company_only doubles as queue:bench_no_verified_email (WP4
    # changed this row's queue fate): a company-only row has no email at
    # all, so `write.bench_decision` benches it same as any other
    # no-verified-email row — it used to double as `queue:no_person_record`
    # (person is None), but the bench check now runs BEFORE the
    # person-is-None check in `queue.add_outcome`, so a company-only row
    # never reaches that branch any more. `queue:no_person_record`'s own
    # fixture is row3 below instead.
    attio1 = _FakeLawAttio()
    queue1 = Queue(attio1)
    before_benched = queue1.stats.benched
    _run_station(led, Screener(attio1, running_campaign_ids=set()),
                Writer(attio1, _NoopResolver(), source_batch="law-fixture"),
                queue1, company_only_row)
    check("company-only row benches for lack of any email, not no_person_record",
          queue1.stats.benched, before_benched + 1)

    # write:no_company_key — company-only, but no domain to key a company by.
    # queue_enabled=False — this row is about the write stage only.
    attio2 = _FakeLawAttio()
    _run_station(led, Screener(attio2, running_campaign_ids=set()),
                Writer(attio2, _NoopResolver(), source_batch="law-fixture"),
                Queue(attio2), no_company_key_row, queue_enabled=False)

    # write:conflicting_identity, doubling as queue:no_person_record — a
    # person row with a review reason in the exact shape
    # `resolve.Resolver.person` writes it (LinkedIn matches one record,
    # email matches a different one — never auto-merged) always hands the
    # queue a `None` person (write.py refuses to write it), and a Verified
    # email (the `_law_row` default) keeps `bench_decision` out of the way,
    # so this is exactly what "no_person_record" means. On the shared `led`
    # now that company-only row above no longer claims that code.
    attio3 = _FakeLawAttio()
    row3 = _law_row(idx, email="conflict@x.example",
                    review_reason="linkedin matches p-1 but email matches p-2")
    _run_station(led, Screener(attio3, running_campaign_ids=set()),
                Writer(attio3, _NoopResolver(), source_batch="law-fixture"),
                Queue(attio3), row3)
    idx += 1

    # Regression: `row.person_record` on a conflicting-identity row is the
    # unconfirmed CANDIDATE the resolver refused to merge (resolve.py), not
    # a person `Writer.write_person` actually wrote (write.py refuses that
    # write outright). Give row3b (a second, isolated instance of the same
    # case) a real candidate record id and re-run it — the real
    # `pipeline.run_pipeline`/`run.py` default — to prove the row we refused
    # to write is never the row that gets staged for outreach: no queue
    # entry is created, and the outcome is `no_person_record`, not `queued`.
    # Isolated ledger only because it duplicates row3's code and the
    # one-row-per-reason check requires each code land on exactly one row.
    candidate = {"id": {"record_id": "candidate-not-written"}, "values": {}}
    row3b = _law_row(idx, email="conflict2@x.example",
                     review_reason="linkedin matches p-1 but email matches p-2",
                     person_record=candidate)
    attio3b = _FakeLawAttio()
    queue3b = Queue(attio3b)
    led3b = pipeline.new_ledger()
    _, _, written_person3b, outcome3b = _run_station(
        led3b, Screener(attio3b, running_campaign_ids=set()),
        Writer(attio3b, _NoopResolver(), source_batch="law-fixture"),
        queue3b, row3b)
    check("write refuses the conflicting-identity person", written_person3b, None)
    check("queue never falls back to the unconfirmed candidate",
          outcome3b, "no_person_record")
    check("no queue entry is created for the refused candidate",
          "candidate-not-written" in attio3b._queued, False)
    idx += 1

    # write:failed — the company create raises; `writer.last_error` (what the
    # exception looked like) must be exactly what lands in the ledger detail,
    # not just a bare "write:failed" with no explanation.
    attio4 = _FakeLawAttio(fail_domain="failcorp.example")
    writer4 = Writer(attio4, _NoopResolver(), source_batch="law-fixture")
    row4 = _law_row(idx, email="fails@x.example", company_domain="failcorp.example")
    _run_station(led, Screener(attio4, running_campaign_ids=set()),
                writer4, Queue(attio4), row4, queue_enabled=False)
    write_stage = led.stage("write")
    check("write:failed detail carries writer.last_error",
          _stop_detail(write_stage, row4.ledger_id), writer4.last_error)
    check("write:failed detail names the simulated failure",
          "simulated" in (writer4.last_error or ""), True)
    idx += 1

    # queue:already_present — an existing person already on the queue list;
    # write just confirms them (merge, not create).
    existing_person = {"id": {"record_id": "existing-person-1"}, "values": {
        "name": [{"first_name": "Ex", "last_name": "Isting", "full_name": "Ex Isting"}],
        "email_addresses": [{"email_address": "ex@existing.example"}]}}
    existing_company = _company("existing-co-1")
    attio5 = _FakeLawAttio(already_queued=["existing-person-1"])
    row5 = _law_row(idx, email="ex@existing.example",
                    person_record=existing_person, company_record=existing_company)
    _run_station(led, Screener(attio5, running_campaign_ids=set()),
                Writer(attio5, _NoopResolver(), source_batch="law-fixture"),
                Queue(attio5), row5, person=existing_person, company=existing_company)
    idx += 1

    # queue:failed — apply mode, and the queue-entries POST always raises.
    attio6 = _FakeLawAttio(dry_run=False, fail_all_queue_entries=True)
    row6 = _law_row(idx, email="q2@x.example")
    _run_station(led, Screener(attio6, running_campaign_ids=set()),
                Writer(attio6, _NoopResolver(), source_batch="law-fixture"),
                Queue(attio6), row6)
    idx += 1

    return idx


def _run_control_and_repaired_rows(led, rows: list) -> None:
    """CSV row 1 (control) and row 5 (linkedin_not_profile, repaired-and-kept)
    each get their own clean run through screen/write/queue and must PASS
    every one of them — the whole point of the control row is that a fully
    clean lead sails through with nothing to report, and the repaired row's
    point is that surviving `clean` with its bad LinkedIn stripped is not
    itself a reason to be held anywhere downstream."""
    from .queue import Queue
    from .screen import Screener
    from .write import Writer

    for row in rows:
        # These rows come off the real law-fixture CSV, mapped by GENERIC,
        # which has no `email_verification` column at all — `row.
        # email_verification` is genuinely `None`, not "Verified", proving
        # `write.bench_decision` treats "we were never told" as sendable
        # (an email is present) rather than benching every row a
        # non-finder source produces. No stamping: that's the whole point
        # of running these through the real GENERIC mapping instead of the
        # `_law_row` fixture helper — see `test_bench_decision_no_column`.
        attio = _FakeLawAttio()
        screener = Screener(attio, running_campaign_ids=set())
        writer = Writer(attio, _NoopResolver(), source_batch="law-fixture")
        queue = Queue(attio)
        verdict, _company, person, outcome = _run_station(
            led, screener, writer, queue, row)
        check(f"control/repaired row {row.source_index}: screen passes",
              verdict.eligible, True)
        check(f"control/repaired row {row.source_index}: write passes "
              "(created, not stopped)", writer.stats.people_created, 1)
        check(f"control/repaired row {row.source_index}: queue passes",
              outcome, "queued")
        check(f"control/repaired row {row.source_index}: lands in no stopped bucket",
              any(row.ledger_id in {s.id for s in led.stage(name)._stopped}
                  for name in ("screen", "write", "queue")),
              False)


def test_ledger_ingest_stations() -> None:
    """One fixture row per ledger reason for every ingest station, driven
    through the exact helpers `pipeline.run_pipeline` uses so this test and
    a real run can never disagree about what a code means."""
    from . import pipeline
    from .normalize import normalize
    from .reasons import REASONS
    from .sources import choose, read_csv

    # ---------------------------------------------------------------- clean
    rows, headers = read_csv(LAW_FIXTURE_CSV)
    check("law fixture: 11 data rows", len(rows), 11)
    mapping, coverage = choose(headers)
    check("law fixture: recognised source", coverage >= pipeline.MIN_COVERAGE, True)
    check("law fixture: 8/13 GENERIC columns, 62% coverage", round(coverage, 2), 0.62)
    kept, dropped = normalize(rows, mapping)
    check("law fixture: 5 kept, 6 dropped", (len(kept), len(dropped)), (5, 6))

    by_idx = {r.source_index: r for r in kept}
    dropped_by_idx = {d.source_index: d.reason for d in dropped}
    # Every CSV row's bucket, named by its 0-based position — the whole point
    # of a literal fixture is that each row's fate is checked by name, not
    # just counted.
    check("row 2 (Front Desk): clean:role_account", dropped_by_idx.get(1), "role_account")
    check("row 3 (Ada Byron): clean:email_malformed", dropped_by_idx.get(2), "email_malformed")
    check("row 4 (Jordan Ellis): clean:linkedin_not_profile, dropped",
          dropped_by_idx.get(3), "linkedin_not_profile")
    check("row 6 (blank name): clean:missing_name", dropped_by_idx.get(5), "missing_name")
    check("row 7 (all blank): clean:no_identifiers", dropped_by_idx.get(6), "no_identifiers")
    check("row 8 (DANA@... dup): clean:in_batch_duplicate",
          dropped_by_idx.get(7), "in_batch_duplicate")
    check("row 1, 5, 9, 10, 11 all kept", set(by_idx), {0, 4, 8, 9, 10})

    repaired = by_idx.get(4)
    check("row 5: repaired-and-kept, linkedin cleared",
          (repaired is not None, getattr(repaired, "linkedin", "missing")), (True, None))
    check("row 5: linkedin_dropped flag set", getattr(repaired, "linkedin_dropped", None), True)
    check("row 5: not ALSO in dropped — the bug this package fixes", 4 in dropped_by_idx, False)

    # A short batch: row 9 is kept by Station 1 but this run's --limit would
    # cut it — kept, not lost, so it stops `clean:over_limit` rather than
    # vanishing. Rows 10 and 11 (company-only) ride the batch through to the
    # write station below.
    batch = [by_idx[0], by_idx[4], by_idx[9], by_idx[10]]
    # clean:not_a_person is a finder-row check and this fixture is GENERIC:
    # one finder row ("John Doe") goes through the same normalize and joins
    # this ledger as row 12 (bug sweep 2026-10-09 #11).
    from .normalize import Dropped
    from .sources import FINDER
    doe = [{"first_name": "John", "last_name": "Doe", "company_domain": "doe.example.com"}]
    _, doe_dropped = normalize(doe, FINDER.bind(list(doe[0])))
    dropped = dropped + [Dropped(len(rows), d.reason, d.detail) for d in doe_dropped]
    led = pipeline.new_ledger()
    pipeline.ledger_clean(led, len(rows) + 1, kept, dropped, batch)
    clean_stage = led.stage("clean")
    check("clean: balances", clean_stage.balance(), None)
    clean_reasons = _by_reason(clean_stage)
    check("clean: every reason has a fixture", set(clean_reasons), set(REASONS["clean"]))
    for reason, ids in clean_reasons.items():
        check(f"clean: {reason} lands in exactly one row", len(ids), 1)
    check("row 9 (Riley Chen): clean:over_limit",
          clean_reasons.get("clean:over_limit"), [by_idx[8].ledger_id])

    # -------------------------------------------------------- match, enrich
    pipeline.ledger_resolved(led, batch)
    check("match: balances", led.stage("match").balance(), None)
    check("enrich: balances", led.stage("enrich").balance(), None)

    # ------------------------------------------------------ screen/write/queue
    _run_control_and_repaired_rows(led, [by_idx[0], by_idx[4]])
    next_idx, screen_row_of = _run_screen_fixtures(led, 1000)
    _run_write_and_queue_fixtures(led, next_idx,
                                  company_only_row=by_idx[9],
                                  no_company_key_row=by_idx[10])

    from .reasons import FLAGS, SCREEN_ACCOUNT_PRECEDENCE

    # ---- screen: 2026-09-15 — annotates, never stops ----
    NINE_PERSON_LEVEL_CODES = {
        "gate:niche", "gate:size", "screen:do_not_contact", "screen:contact_status",
        "screen:no_channel", "screen:cooling_off", "screen:running_campaign",
        "screen:in_play", "screen:open_deal",
    }
    screen_stage = led.stage("screen")
    check("screen: balances", screen_stage.balance(), None)
    check("screen: stopped list is now empty (annotates, never stops)",
          screen_stage._stopped, [])
    screen_flags = _by_flag(screen_stage)
    check("screen: flags every one of the nine person-level suppression codes",
          set(screen_flags) >= NINE_PERSON_LEVEL_CODES, True)
    check("screen: every flagged code is in FLAGS['screen']",
          set(screen_flags) <= FLAGS["screen"], True)

    for name in ("write", "queue"):
        stage = led.stage(name)
        check(f"{name}: balances", stage.balance(), None)
        by_reason = _by_reason(stage)
        expected = set(REASONS[name])
        if name == "queue":
            # The suppressed row's ONE terminal bucket is now `queue`
            # (2026-09-15: screen used to stop these, double-counting the
            # row across two stages). 13 codes: the 4 queue:* plus the 9
            # person-level suppression codes above — the seven account/
            # slice/cap codes are excluded here for the same reason they
            # always were: this law fixture's companies all compute
            # Available (every row carries a Verified email — see
            # `_law_row`'s default — so `incoming_emailable=1` keeps every
            # one of them off Exhausted, and none is given an injected
            # account history to be In sequence/Cooling/Engaged/Blocked/at
            # cap from). `test_ledger_finder_stations` proves all seven
            # with real account fixtures.
            expected = set(REASONS["queue"]) - set(SCREEN_ACCOUNT_PRECEDENCE)
        check(f"{name}: every reason has a fixture", set(by_reason), expected)
        for reason, ids in by_reason.items():
            check(f"{name}: {reason} lands in exactly one row", len(ids), 1)

    # screen:contact_status must carry the actual status, not just the code —
    # "Unsubscribed" rides in the detail so the report is legible on its own.
    # The terminal stop is now on `queue` (screen only flags), so the check
    # moves there; the same detail must also survive onto the screen flag.
    queue_stage = led.stage("queue")
    contact_status_row = screen_row_of["screen:contact_status"]
    queue_status_detail = _stop_detail(queue_stage, contact_status_row)
    check("queue:contact_status detail names the status",
          "Unsubscribed" in (queue_status_detail or ""), True)
    screen_status_detail = _flag_detail(screen_stage, contact_status_row)
    check("screen flag detail also names the status",
          "Unsubscribed" in (screen_status_detail or ""), True)

    # Every one of the nine suppressed rows must ALSO have passed `write` —
    # the whole point of the fix: suppression at screen never means "held
    # back from write," it means "not queued."
    write_stage = led.stage("write")
    for reason in NINE_PERSON_LEVEL_CODES:
        rid = screen_row_of[reason]
        check(f"{reason}: suppressed row also passed write",
              rid in write_stage._passed, True)

    check("law fixture: every station balances", led.balanced(), True)

    # THE REGRESSION TEST FOR THE WHOLE FIX: none of the nine person-level
    # suppression fixtures is EVER stopped in more than one stage. Before
    # 2026-09-15 a suppressed row was stopped at `screen` AND (separately)
    # passed at `write` — never a double *stop*, but the row showed up as a
    # terminal outcome in two stages of the funnel. Now it is stopped
    # exactly once, at `queue`.
    #
    # Scoped to the fixtures this fix actually touches, not the whole
    # ledger: `_run_write_and_queue_fixtures` (unchanged by this unit) has
    # two OTHER, pre-existing, intentional double-stops of its own that
    # predate and are orthogonal to this fix — a company-only row
    # (`write:company_only` + `queue:bench_no_verified_email`: no person to
    # write, no email to send to) and a conflicting-identity row
    # (`write:conflicting_identity` + `queue:no_person_record`: write
    # refused the write, queue has nobody to queue) — both documented in
    # that helper's own comments as deliberate "doubling". Those are two
    # independent facts about a row that never had a person-level screen
    # verdict to begin with, not the screen/write double-count this fix
    # closes, so `_stops_by_row` stays a general-purpose helper but this
    # assertion is scoped to what the fix actually changed.
    stops = _stops_by_row(led)
    suppressed_rows = set(screen_row_of.values())
    check("REGRESSION: every suppressed row is stopped in at most one stage",
          all(len(stops.get(rid, [])) <= 1 for rid in suppressed_rows), True)


def _finder_account_person(pid, *, verified=True, slice_=None) -> dict:
    """A minimal existing-person fixture for account_state purposes only —
    just enough for `verified_people`/`active_slices` to see them."""
    values: dict = {}
    if verified:
        values["email_addresses"] = [{"email_address": f"{pid}@existing.example"}]
        values["email_verification"] = [{"option": {"title": "Verified"}}]
    if slice_:
        values["slice"] = [{"value": slice_}]
    return {"id": {"record_id": pid}, "values": values}


def _finder_account_enrollment(rid, pid, *, last_contacted=None, ended_date=None,
                               interest_status=None) -> dict:
    values: dict = {"person": [{"target_record_id": pid}]}
    if last_contacted:
        values["last_contacted"] = [{"value": last_contacted}]
    if ended_date:
        values["ended_date"] = [{"value": ended_date}]
    if interest_status:
        values["interest_status"] = [{"option": {"title": interest_status}}]
    return {"id": {"record_id": rid}, "values": values}


def test_ledger_finder_stations() -> None:
    """The package's outcome test: the 12-row finder fixture through the same
    screen -> write -> queue helper the law fixture uses, this time with real
    account histories injected so every new screen code and the new queue
    code each get a fixture row (context/process/e2e-tests.md). One shared
    `_FakeLawAttio` carries every account, keyed by `company_domain` — real
    Attio record ids would work identically, the domain is just a
    convenient, readable id for a fixture that has one account per domain.

    **Fixed 2026-09-15** (was an open issue in this docstring): `screen:
    slice_active` and `screen:account_cap` used to be structurally
    unreachable through `Screener.screen()`. `screen._account_codes` only
    ran the slice/cap rule in the branch taken when `AccountView.available`
    was True; but `account_state.account_view` can only reach `'Available'`
    once `active_person_ids` is empty — precedence step 3, "In sequence",
    fires on ANY non-empty `active_person_ids` *before* Available is ever
    considered — and `at_cap`/`active_slices` (what the slice/cap rule
    reads) are themselves derived from that same `active_person_ids`. So the
    moment there was even one recently-active person to make `slice_active`
    or `account_cap` true, the account had already been routed to
    `screen:account_in_sequence` instead, one branch earlier — the effective
    account limit was ONE active person, not the four `04-decision-layer.md`
    node 4 calls for.
    Fix: `AccountView.fillable` (account_state.py) — Available, or In
    sequence with room — and `_account_codes` now branches on `not view.
    fillable` instead of `not view.available`, so the slice/cap rule runs
    on an In-sequence account too. Blocked/Engaged/Cooling/Exhausted still
    block outright; only "In sequence" changed meaning here, from "stop"
    to "keep checking room." One side effect: `screen:account_in_sequence`
    stays in the reason vocabulary (`ACCOUNT_STATE_TO_CODE`) but
    `Screener.screen()` itself can no longer produce it — row 6 below,
    which used to be this bug's example, now demonstrates the fix instead
    (an In-sequence account still accepting a distinct-slice fill), and
    rows 10/11 demonstrate `slice_active`/`account_cap` firing for real.
    """
    from datetime import date

    from . import pipeline
    from .enrich import enrich_row
    from .queue import Queue
    from .reasons import REASONS, SCREEN_ACCOUNT_PRECEDENCE
    from .screen import Screener
    from .sources import choose, read_csv
    from .write import Writer

    TODAY = date(2026, 9, 14)

    rows, headers = read_csv(FINDER_SAMPLE_CSV)
    mapping, _coverage = choose(headers)
    check("finder stations: mapping is finder", mapping.name, "finder")
    kept, dropped = normalize(rows, mapping)
    check("finder stations: 14 kept, 0 dropped", (len(kept), len(dropped)), (14, 0))
    for row in kept:
        enrich_row(row)
    by_name = {(r.first_name, r.last_name): r for r in kept}

    domains = ("northgate-pm.example.com", "harborlight-pm.example.com", "stonebridge-pm.example.com",
              "cedarline-pm.example.com", "ridgeway-pm.example.com", "ambergate-pm.example.com",
              "fernhollow-pm.example.com", "blackrock-pm.example.com", "willowbend-pm.example.com",
              "lakecrest-pm.example.com", "dunmore-pm.example.com")
    companies = {d: _company(d, account_status=("Do Not Contact" if d == "blackrock-pm.example.com"
                                                else None))
                for d in domains}

    account_people = {
        "cedarline-pm.example.com": [_finder_account_person("existing-cedarline-1")],
        "willowbend-pm.example.com": [_finder_account_person("existing-willowbend-1",
                                                          slice_="Leasing/L2/sales")],
        "lakecrest-pm.example.com": [
            _finder_account_person("existing-lakecrest-1", slice_="Ops/L3/sales"),
            _finder_account_person("existing-lakecrest-2", slice_="Leasing/L2/sales"),
            _finder_account_person("existing-lakecrest-3", slice_="Maintenance/L2/sales"),
            _finder_account_person("existing-lakecrest-4", slice_="Ops/L4/podcast"),
        ],
    }
    account_enrollments = {
        "ridgeway-pm.example.com": [_finder_account_enrollment(
            "enr-ridgeway-1", "existing-ridgeway-1", last_contacted="2026-09-12")],
        "ambergate-pm.example.com": [_finder_account_enrollment(
            "enr-ambergate-1", "existing-ambergate-1", interest_status="Interested")],
        "fernhollow-pm.example.com": [_finder_account_enrollment(
            "enr-fernhollow-1", "existing-fernhollow-1",
            last_contacted="2026-09-02", ended_date="2026-09-09")],
        "willowbend-pm.example.com": [_finder_account_enrollment(
            "enr-willowbend-1", "existing-willowbend-1", last_contacted="2026-09-10")],
        "lakecrest-pm.example.com": [
            _finder_account_enrollment(f"enr-lakecrest-{i}", f"existing-lakecrest-{i}",
                                       last_contacted="2026-09-13")
            for i in range(1, 5)
        ],
    }

    attio = _FakeLawAttio(account_people=account_people, account_enrollments=account_enrollments)
    screener = Screener(attio, running_campaign_ids=set(), today=TODAY)
    writer = Writer(attio, _NoopResolver(), source_batch="finder-fixture")
    queue = Queue(attio)
    led = pipeline.new_ledger()
    pipeline.ledger_clean(led, len(rows), kept, dropped, kept)
    pipeline.ledger_resolved(led, kept)

    def run(row, *, queue_enabled=True):
        row.company_record = companies[row.company_domain]
        return _run_station(led, screener, writer, queue, row,
                            company=companies[row.company_domain], queue_enabled=queue_enabled)

    ada, ben = by_name[("Ada", "Morrow")], by_name[("Ben", "Ruiz")]
    cara = by_name[("Cara", "Noble")]
    dev = by_name[("Dev", "Patel")]
    finn = by_name[("Finn", "Okoro")]
    gia = by_name[("Gia", "Marsh")]
    hugo = by_name[("Hugo", "Lind")]
    iris = by_name[("Iris", "Vega")]
    jonas = by_name[("Jonas", "Pike")]
    kira = by_name[("Kira", "Sol")]
    liam = by_name[("Liam", "Ashby")]

    v1, _, _, o1 = run(ada)
    v2, _, _, o2 = run(ben)
    check("row 1 (northgate/Ada): available account, queued", (v1.eligible, o1), (True, "queued"))
    check("row 2 (northgate/Ben): available account, queued", (v2.eligible, o2), (True, "queued"))
    check("rows 1 and 2 carry two distinct slices, one account",
          ada.slice != ben.slice, True)

    v3, _, _, o3 = run(cara)
    check("row 3 (harborlight/Cara): queues, slice Ops/L4/podcast now that "
          "outreach_track is known", (v3.eligible, o3, cara.slice),
          (True, "queued", "Ops/L4/podcast"))

    v4, wc4, wp4, o4 = run(dev)
    check("row 4 (stonebridge/Dev): screen passes", v4.eligible, True)
    dev_create = next(v for obj, v in attio.created if obj == "people"
                      and v.get("email_addresses") == [dev.email])
    check("row 4: person write carries email_verification Catch-all, "
          "NOT benched (decisions.md: catch-all sends)",
          (dev_create.get("email_verification"), dev_create.get("bench")), ("Catch-all", None))
    company_merge = next((v for obj, rid, v in attio.merged
                         if obj == "companies" and rid == "stonebridge-pm.example.com"), {})
    check("row 4: company write carries catch_all Yes", company_merge.get("catch_all"), "Yes")
    check("row 4: queue sends the catch-all address — it is its own "
          "sendable state, not benched", o4, "queued")

    # row 5 (cedarline) — isolated ledger, following the conflicting-
    # identity fixture's precedent in `_run_write_and_queue_fixtures`: kept
    # off the shared `led` so its LinkedIn-only bench stop doesn't have to
    # coexist with whatever else the shared ledger asserts about `queue`.
    elle = by_name[("Elle", "Fontaine")]
    elle.company_record = companies["cedarline-pm.example.com"]
    led5 = pipeline.new_ledger()
    v5, _, wp5, o5 = _run_station(led5, screener, writer, queue, elle,
                                  company=companies["cedarline-pm.example.com"])
    check("row 5: screen passes on the LinkedIn channel "
          "(account not Exhausted — one existing Verified person)", v5.eligible, True)
    check("row 5: write creates the person (no email, LinkedIn-only)", wp5 is not None, True)
    elle_create = next(v for obj, v in attio.created if obj == "people"
                       and v.get("linkedin") == elle.linkedin)
    check("row 5: write sets bench True", elle_create.get("bench"), True)
    check("row 5: queue benches for lack of a verified email", o5, "bench_no_verified_email")

    # row 6 (ridgeway) demonstrates the fix directly: the account is In
    # sequence (existing-ridgeway-1, contacted 2 days ago, well inside the
    # 7-day reply window) but has only 1 of 4 slots active and no known
    # active slice, and Finn's own slice ("Ops/L2/sales", from
    # outreach_track) doesn't collide with anything — so he still queues.
    # Before the fix this account read `screen:account_in_sequence` and
    # stopped every candidate regardless of room.
    v6, _, _, o6 = run(finn)
    check("row 6 (ridgeway): account In sequence but under cap, distinct "
          "slice -> still fillable", (v6.eligible, o6), (True, "queued"))

    v7, _, _, _ = run(gia)
    check("row 7 (ambergate): stops screen:account_engaged",
          v7.codes[0] if not v7.eligible else None, "screen:account_engaged")

    v8, _, _, _ = run(hugo)
    check("row 8 (fernhollow): stops screen:account_cooling",
          v8.codes[0] if not v8.eligible else None, "screen:account_cooling")
    # The terminal stop moved from `screen` to `queue` on 2026-09-15 — screen
    # only flags a suppressed row now, it never stops one — so the detail
    # check moves to the queue stop.
    screen_stage = led.stage("screen")
    queue_stage = led.stage("queue")
    cooling_detail = _stop_detail(queue_stage, hugo.ledger_id)
    check("row 8: view's next_sweep is 2026-09-23, and it's in the detail",
          "2026-09-23" in (cooling_detail or ""), True)

    v9, _, _, _ = run(iris)
    check("row 9 (blackrock): stops screen:account_blocked",
          v9.codes[0] if not v9.eligible else None, "screen:account_blocked")

    v12, _, _, o12 = run(liam)
    check("row 12 (dunmore): stops screen:account_exhausted",
          v12.codes[0] if not v12.eligible else None, "screen:account_exhausted")

    # ---- rows 10 and 11 — the fix, proven live against Screener.screen ----
    #
    # willowbend: one active person already IN Jonas's own slice
    # ("Leasing/L2/sales" both sides) -> screen:slice_active.
    # lakecrest: four active people in four distinct slices (at
    # ACCOUNT_CAP) and Kira's own slice ("Maintenance/L3/sales") doesn't
    # match any of them -> screen:account_cap, not slice_active — proving
    # the elif chain still checks collision before cap, it's just that this
    # candidate doesn't collide.
    # Isolated ledgers: both would otherwise re-claim a code row 6 or each
    # other already owns on the shared ledger's one-row-per-reason check.
    led10 = pipeline.new_ledger()
    v10, _, _, _ = _run_station(led10, screener, writer, queue, jonas,
                                company=companies["willowbend-pm.example.com"])
    check("row 10 (willowbend, colliding slice) is NOT eligible", v10.eligible, False)
    check("row 10 lands on screen:slice_active — the account is In "
          "sequence, but this exact slice is already taken there",
          v10.codes[0], "screen:slice_active")

    led11 = pipeline.new_ledger()
    v11, _, _, _ = _run_station(led11, screener, writer, queue, kira,
                                company=companies["lakecrest-pm.example.com"])
    check("row 11 (lakecrest, four active distinct slices) is NOT eligible",
          v11.eligible, False)
    check("row 11 lands on screen:account_cap — In sequence, no collision, "
          "but all 4 slots are already active",
          v11.codes[0], "screen:account_cap")

    # ---- the refill regression: incoming_emailable must un-Exhaust ----
    # Same empty dunmore account, but this candidate carries a Verified
    # email (not just LinkedIn, unlike Liam) — it must NOT stop
    # screen:account_exhausted, and it must reach the queue as `queued`.
    # This is the defect `incoming_emailable` exists to prevent: a refill
    # candidate suppressed by the very emptiness they're there to fix.
    refill = _law_row(2000, name="Nadia Ashby", first_name="Nadia", last_name="Ashby",
                      email="nadia.ashby@dunmore-pm.example.com", email_verification="Verified",
                      company_domain="dunmore-pm.example.com", role_type="Leasing",
                      target_level="L2", company_record=companies["dunmore-pm.example.com"])
    enrich_row(refill)
    led12b = pipeline.new_ledger()
    # A fresh Screener, not the shared one above — `screener._account_cache`
    # caches an `AccountView` per company id with no `incoming_emailable` in
    # the key, so replaying dunmore through the SAME Screener that already
    # cached it Exhausted for Liam (row 12) would return that stale view
    # regardless of this row's own email. A real refill sweep is a new CLI
    # run / new Screener anyway, so this isn't a workaround, it's the
    # realistic shape — same precedent as `attio3b` in
    # `_run_write_and_queue_fixtures` (a fresh instance, not a shared one).
    screener_refill = Screener(attio, running_campaign_ids=set(), today=TODAY)
    v12b, _, wp12b, o12b = _run_station(led12b, screener_refill, writer, queue, refill,
                                        company=companies["dunmore-pm.example.com"])
    check("refill candidate: NOT stopped by screen:account_exhausted", v12b.eligible, True)
    check("refill candidate: queues", o12b, "queued")

    # ---- coverage ----
    check("finder stations: screen balances", screen_stage.balance(), None)
    check("finder stations: screen never stops a row (annotates only)",
          screen_stage._stopped, [])
    check("finder stations: queue balances", queue_stage.balance(), None)

    queue_by_reason = _by_reason(queue_stage)
    # The four account-state codes the SHARED ledger reaches, each proven
    # on exactly one row — checked against the QUEUE stage now (2026-09-15:
    # screen only flags a suppressed row, `queue` is where it terminally
    # stops). `screen:account_in_sequence` is excluded on purpose — the fix
    # above means Screener.screen() can no longer emit it (see this
    # function's docstring); `slice_active`/`account_cap` are excluded too,
    # not because they're unreachable any more but because rows 10/11 prove
    # them on their OWN isolated ledgers instead (checked right below), same
    # reason those two live off the shared `led`.
    reachable_account_codes = set(SCREEN_ACCOUNT_PRECEDENCE) - {
        "screen:account_in_sequence", "screen:slice_active", "screen:account_cap"}
    check("finder stations: four reachable-on-this-ledger account codes "
          "each land on one row",
          {c for c in queue_by_reason if c in SCREEN_ACCOUNT_PRECEDENCE},
          reachable_account_codes)
    for reason in reachable_account_codes:
        check(f"finder stations: {reason} lands in exactly one row",
              len(queue_by_reason.get(reason, [])), 1)
    check("finder stations: screen:slice_active proven on row 10's own ledger",
          _by_reason(led10.stage("queue")).get("screen:slice_active"),
          [jonas.ledger_id])
    check("finder stations: screen:account_cap proven on row 11's own ledger",
          _by_reason(led11.stage("queue")).get("screen:account_cap"),
          [kira.ledger_id])
    check("finder stations: no row on the shared ledger benches for lack "
          "of a verified email any more (Catch-all sends)",
          queue_by_reason.get("queue:bench_no_verified_email"), None)
    check("finder stations: row 5 (elle, LinkedIn-only) benches on its own "
          "ledger instead",
          _by_reason(led5.stage("queue")).get("queue:bench_no_verified_email"),
          [elle.ledger_id])
    check("finder stations: led balanced", led.balanced(), True)

    # THE REGRESSION TEST FOR THE WHOLE FIX (see test_ledger_ingest_stations
    # for the full rationale and the two documented, pre-existing, unrelated
    # exceptions this scoping sidesteps). Every account-suppressed row on
    # the shared ledger — gia, hugo, iris, liam — is stopped exactly once,
    # at `queue`, never also at `screen`.
    stops = _stops_by_row(led)
    suppressed_rows = {gia.ledger_id, hugo.ledger_id, iris.ledger_id, liam.ledger_id}
    check("REGRESSION: every account-suppressed row is stopped in at most one stage",
          all(len(stops.get(rid, [])) <= 1 for rid in suppressed_rows), True)
    check("REGRESSION: row 10 (jonas, own ledger) stopped in at most one stage",
          len(_stops_by_row(led10).get(jonas.ledger_id, [])) <= 1, True)
    check("REGRESSION: row 11 (kira, own ledger) stopped in at most one stage",
          len(_stops_by_row(led11).get(kira.ledger_id, [])) <= 1, True)


def test_ledger_dispatch_stations() -> None:
    """One `execute()` run that produces every dispatch/route/preflight/push
    code at once (`preflight:email` excluded — it cannot fire on this path,
    see `test_ledger_preflight_email_code`), asserting the ledger's view
    against the same legacy counters the pre-retrofit code produced.

    WPU9 (2026-09-19, commit a1ede33) folded six more closed reasons in:
    `preflight:missing_variable`, `preflight:unrendered_variable`,
    `preflight:note_too_long`, `preflight:recipient_country`,
    `preflight:seat_cannot_pace` (all five reachable only through a
    LinkedIn lead, routed to the LinkedIn engine provider — see
    `test_preflight._build_gate_fixture`'s own batch 4, whose approach
    this reuses: a dedicated company+campaign per code, `account_views`
    left to resolve to 'Available' so no account-state code can outrank
    the one code each row exists to prove) and `push:held_unknown` (any
    provider's `add_lead` raising `engine_client.EngineUnknown` takes this
    path — proven here on the plain Email fake, no LinkedIn wiring needed
    for that one)."""
    from .dispatch import CHANNELS_KEY, Dispatcher, PERSON_CHANNEL_KEY, segment_key
    from .provider import Account, Campaign, Step, Variant
    from .reasons import REASONS

    def campaign(cid, token, **overrides):
        return _campaign(id=cid, name=f"Podcast/l4/owner/11-250/{token}", **overrides)

    from datetime import date, timedelta

    companies = [
        _company("co-live-1"), _company("co-live-2"), _company("co-live-3"),
        _company("co-live-4"), _company("co-live-5"), _company("co-live-6"),
        _company("co-hook"),
        _company("co-icp", niche="Solar"),
        _company("co-unrouted", size="51-250"),
        _company("co-dead"),
        _company("co-missingvar"),
        # WP6b: the six new gate:* codes, each its own default-shaped
        # company (matching co-live-*'s niche/size, so it lands in the same
        # SK_LIVE segment with no new routing entry needed).
        _company("co-blocked", sweep_state="Blocked"),
        _company("co-engaged", associated_deals=True),
        _company("co-cooling"),
        _company("co-stale"),
        _company("co-hooknotapproved"),
        # WPU9: a seventh SK_LIVE company for `push:held_unknown` — default
        # shaped (same niche/size/seniority as co-live-1..6), so its person
        # joins SK_LIVE and routes to `cid-a` with no new routing entry,
        # exactly like the six gate:* companies just above.
        _company("co-live-7"),
        # WPU9: five more, one per new LinkedIn/Unipile preflight code,
        # each its own company (default-shaped — in-ICP niche/size — the
        # only thing that gives each its own segment is the person's own
        # `seniority`, below).
        _company("co-li-missingvar"), _company("co-li-unrendered"),
        _company("co-li-notelong"), _company("co-li-country"),
        _company("co-li-seatpace"),
    ]
    by_id = {c["id"]["record_id"]: c for c in companies}

    # SK_LIVE: eight people sharing one segment, routed to the one live
    # campaign `cid-a` — every preflight and push code that isn't ICP or
    # its own segment lives here.
    # `preflight:slice_collision` — replaces the old `one_per_company` slot
    # here (2026-09-15): same company, same `slice`, so the second collides.
    # `preflight:account_cap` needs a company over the 4-person cap, which
    # would add fixture weight (and shift every downstream stage count)
    # this shared path doesn't carry for its other codes either — see the
    # `gate:account_cap`/`gate:slice_active` note below for the same
    # reasoning. Its dedicated fixture is `test_preflight.
    # test_judge_batch_account_cap_and_slice_collision`.
    p_onepercompanyA = _person("p-onepercompanyA", "Ana", "Alpha", "a@x1.example",
                               company="co-live-1", slice="Ops/L2/sales")
    p_onepercompanyB = _person("p-onepercompanyB", "Bea", "Beta", "b@x1.example",
                               company="co-live-1", slice="Ops/L2/sales")
    p_exhausted = _person("p-exhausted", "Xen", "Ausd", "x@x2.example", company="co-live-2")
    p_failed = _person("p-failed", "Fay", "Fail", "f@x3.example", company="co-live-3")
    p_alreadyenrolled = _person("p-alreadyenrolled", "Al", "Ready", "al@x4.example",
                                company="co-live-4")
    p_ininstantly = _person("p-ininstantly", "In", "Stant", "in@x5.example",
                            company="co-live-5")
    p_firstname = _person("p-firstname", "Mitch,", "", "mw@x6.example",
                          company="co-live-6")
    p_hook = _person("p-hook", "Hu", "Ook", "hook@x7.example", company="co-hook", hook=None)

    # WP6b's six new gate:* codes, each its own SK_LIVE person, otherwise
    # clean (default hook_status="approved" so `hook`/`hook_not_approved`
    # never cross-fire on the ones not testing that rule).
    p_blocked = _person("p-blocked", "Bea", "Block", "block@x14.example", company="co-blocked")
    p_engaged = _person("p-engaged", "En", "Gage", "engage@x15.example", company="co-engaged")
    p_cooling = _person("p-cooling", "Cool", "Down", "cooling@x16.example", company="co-cooling")
    # Benched, and the verification is 45 days old (limit 30) — must be
    # re-verified before dispatch (decisions.md).
    p_stale = _person("p-stale", "Stan", "Ley", "stale@x17.example", company="co-stale",
                      bench=True,
                      verification_active_from=(date.today() - timedelta(days=45)).isoformat())
    p_hooknotapproved = _person("p-hooknotapproved", "Hank", "Draft", "hna@x18.example",
                                company="co-hooknotapproved", hook_status="draft")
    # WPU9: `push:held_unknown`, an eighth SK_LIVE person (default shaped,
    # otherwise clean) — reaches push exactly like every other clean SK_LIVE
    # row, then the EMAIL provider's own `add_lead` raises
    # `engine_client.EngineUnknown` for this one email (see
    # `_UnknownOutcomeInstantly` below), holding the row without rolling
    # the enrollment back.
    p_heldunknown = _person("p-heldunknown", "Holly", "Dune", "held@x19.example",
                            company="co-live-7")
    # gate:catch_all_cap is NOT fixtured here on purpose — not because it
    # can't fire any more (WP6b review fix: `dispatch._email_ok` now
    # accepts Catch-all, matching `write.SENDABLE_VERIFICATION`, so it IS
    # reachable — see `test_preflight.test_judge_batch_catch_all_cap`), but
    # because a second Catch-all person at the same company here would need
    # its own `slice` bookkeeping to avoid ALSO colliding with
    # `preflight:slice_collision`/`preflight:account_cap`, which is noise
    # this fixture doesn't need. Its own dedicated fixture is
    # `test_preflight.test_gate_fixture_all_codes_reachable`.

    # Each of these gets its own segment (a distinct company niche/size or
    # person seniority), so its route/preflight/push code can't collide with
    # SK_LIVE's.
    p_icp = _person("p-icp", "Ike", "Cee", "icp@x8.example", company="co-icp")
    p_unrouted = _person("p-unrouted", "Uni", "Routed", "ur@x9.example",
                         company="co-unrouted", seniority="Manager")
    p_dead = _person("p-dead", "Dee", "Add", "dead@x10.example",
                     company="co-dead", seniority="Coordinator")
    p_missingvar = _person("p-missingvar", "Miss", "Ing", "mv@x11.example",
                           company="co-missingvar", seniority="VP")

    # WPU9: the five new LinkedIn/Unipile preflight codes, each its own
    # LinkedIn lead on its own segment (a distinct `seniority`, matching
    # `p_unrouted`/`p_dead`/`p_missingvar`'s own trick just above), routed
    # to its own dedicated Unipile campaign below. `verified=None` (no
    # email at all) mirrors `p_linkedin`'s own LinkedIn-only shape —
    # identity here is the profile URL, never an email address.
    p_li_missingvar = _person(
        "p-li-missingvar", "Mia", "Vance", None, verified=None,
        company="co-li-missingvar", seniority="LI-MissingVar",
        linkedin="https://www.linkedin.com/in/li-missingvar")
    p_li_unrendered = _person(
        "p-li-unrendered", "Uma", "Reyes", None, verified=None,
        company="co-li-unrendered", seniority="LI-Unrendered",
        linkedin="https://www.linkedin.com/in/li-unrendered")
    p_li_notelong = _person(
        "p-li-notelong", "Nola", "Long", None, verified=None,
        company="co-li-notelong", seniority="LI-NoteLong",
        linkedin="https://www.linkedin.com/in/li-notelong")
    p_li_country = _person(
        "p-li-country", "Cora", "North", None, verified=None,
        company="co-li-country", seniority="LI-Country",
        linkedin="https://www.linkedin.com/in/li-country")
    # `preflight:recipient_country` (PRD §2.3/§7.5): a non-US country on
    # file, the ONLY timezone refusal — a missing/unmappable US state
    # defaults and passes instead. Set directly on `values`, the same way
    # `p_linkedin` above sets `linkedin` directly: `_person` has no
    # `location=` kwarg.
    p_li_country["values"]["primary_location"] = [
        {"region": "Ontario", "country_code": "CA"}]
    p_li_seatpace = _person(
        "p-li-seatpace", "Seth", "Pace", None, verified=None,
        company="co-li-seatpace", seniority="LI-SeatPace",
        linkedin="https://www.linkedin.com/in/li-seatpace")

    # Stage-1-only: never reach a segment at all.
    p_nolinkedin = _person("p-nolinkedin", "No", "Link", "nl@x12.example", verified=None)
    p_linkedin = _person("p-linkedin", "Link", "Person", "lp@x13.example", verified=None)
    p_linkedin["values"]["linkedin"] = [{"value": "https://www.linkedin.com/in/lp"}]

    people = [p_onepercompanyA, p_onepercompanyB, p_exhausted, p_failed,
             p_alreadyenrolled, p_ininstantly, p_firstname, p_hook, p_icp,
             p_unrouted, p_dead, p_missingvar, p_nolinkedin, p_linkedin,
             p_blocked, p_engaged, p_cooling, p_stale, p_hooknotapproved,
             p_heldunknown, p_li_missingvar, p_li_unrendered, p_li_notelong,
             p_li_country, p_li_seatpace]

    enr_exhausted = {"id": {"record_id": "enr-ex"}, "values": {
        "person": [{"target_record_id": "p-exhausted"}],
        "campaign_name": [{"value": "Podcast/l4/owner/11-250/podcast-invite"}],
        "instantly_campaign_id": [{"value": "cid-old"}]}}
    enr_alreadyenrolled = {"id": {"record_id": "enr-ae"}, "values": {
        "person": [{"target_record_id": "p-alreadyenrolled"}],
        "campaign_name": [{"value": "PM list all in one"}],
        "instantly_campaign_id": [{"value": "cid-a"}]}}
    # account_state.account_view derives Cooling from enrollment activity —
    # sequence ended 5 days ago, so today < ended + 14-day cooldown, and no
    # `person`/activity field here keeps this account out of "In sequence".
    enr_cooling = {"id": {"record_id": "enr-cooling"}, "values": {
        "company": [{"target_record_id": "co-cooling"}],
        "ended_date": [{"value": (date.today() - timedelta(days=5)).isoformat()}]}}

    class _RaisingAttio(_FakeAttio):
        """Like `_FakeAttio`, but the enrollment create for one person
        raises — the fixture for `push:failed`."""
        def __init__(self, *a, fail_person=None, **kw):
            super().__init__(*a, **kw)
            self.fail_person = fail_person

        def create(self, obj, values):
            if obj == "campaign_enrollments" and values.get("person", [{}])[0] \
                    .get("target_record_id") == self.fail_person:
                raise RuntimeError("attio create failed: simulated")
            return super().create(obj, values)

    attio = _RaisingAttio(people, companies, [enr_exhausted, enr_alreadyenrolled, enr_cooling],
                          dry_run=True, ghost_entries=["p-ghost"], fail_person="p-failed")
    inst = _UnknownOutcomeInstantly(
        {"cid-a": campaign("cid-a", "podcast-invite"),
         "cid-dead": campaign("cid-dead", "completed-campaign", status=3)},
        membership={"in@x5.example": {"cid-other"}}, dry_run=True,
        hold_unknown={"held@x19.example"})

    # WPU9: the five new LinkedIn campaigns, one per new preflight code,
    # all `li/sales/...` (never a hook lane) so `preflight:hook` never
    # cross-fires. Bodies use `{{double-brace}}` tokens throughout — the
    # LinkedIn engine's own render pipeline (`render_linkedin.py`).
    li_missingvar_campaign = Campaign(
        id="cid-li-missingvar", name="li/sales/L3/Ops/note-mv", status="active",
        steps=(Step(delay_after_days=0,
                    variants=(Variant(subject="", body="hi {{first_name}}, quick one"),)),
               Step(delay_after_days=3,
                    variants=(Variant(subject="", body="more soon\n\n- {{sender_first_name}}"),))),
        # A healthy seat with NO first name: `no_seat` looks only at
        # `.healthy` (stays False), but `judge_campaign` never sets
        # `sender_first_name` without a truthy `from_name` — so this is the
        # ONLY thing wrong with this campaign, exactly what render rule
        # 2/4 (blank `sender_first_name`) needs to fire alone.
        senders=("seat-noname",), bcc=(), text_only=True)
    li_unrendered_campaign = Campaign(
        id="cid-li-unrendered", name="li/sales/L3/Ops/note-ur", status="active",
        steps=(Step(delay_after_days=0,
                    variants=(Variant(subject="", body="hi {{first_name}}, saw {{mystery_token}}"),)),
               Step(delay_after_days=3,
                    variants=(Variant(subject="", body="more soon\n\n- {{sender_first_name}}"),))),
        senders=("seat-ok",), bcc=(), text_only=True)
    li_notelong_campaign = Campaign(
        id="cid-li-notelong", name="li/sales/L3/Ops/note-nl", status="active",
        steps=(Step(delay_after_days=0,
                    variants=(Variant(subject="", body="hi {{first_name}}, " + ("context " * 40)
                                      + "- {{sender_first_name}}"),)),
               Step(delay_after_days=3,
                    variants=(Variant(subject="", body="more soon\n\n- {{sender_first_name}}"),))),
        senders=("seat-ok",), bcc=(), text_only=True)
    li_country_campaign = Campaign(
        id="cid-li-country", name="li/sales/L3/Ops/note-co", status="active",
        steps=(Step(delay_after_days=0,
                    variants=(Variant(subject="", body="hi {{first_name}}, quick one"),)),
               Step(delay_after_days=3,
                    variants=(Variant(subject="", body="more soon\n\n- {{sender_first_name}}"),))),
        senders=("seat-ok",), bcc=(), text_only=True)
    li_seatpace_campaign = Campaign(
        id="cid-li-seatpace", name="li/sales/L3/Ops/note-sp", status="active",
        steps=(Step(delay_after_days=0,
                    variants=(Variant(subject="", body="hi {{first_name}}, quick one"),)),
               Step(delay_after_days=3,
                    variants=(Variant(subject="", body="more soon\n\n- {{sender_first_name}}"),))),
        senders=("seat-ok",), bcc=(), text_only=True,
        # `preflight:seat_cannot_pace`: the governor's own peek said this
        # seat cannot pace another send today — a CAMPAIGN-level blocking
        # fact (`blocking_codes`), never a `failures` entry, so the render
        # gate above still runs clean and only this one code fires.
        raw={"seatCapacity": {"canPace": False, "reason": "seat cooling down"}})

    li_provider = _FakeUnipile(
        {"cid-li-missingvar": li_missingvar_campaign,
         "cid-li-unrendered": li_unrendered_campaign,
         "cid-li-notelong": li_notelong_campaign,
         "cid-li-country": li_country_campaign,
         "cid-li-seatpace": li_seatpace_campaign},
        membership={}, dry_run=True,
        seats={"seat-ok": Account(email="seat-ok", from_name="Luka", healthy=True),
              "seat-noname": Account(email="seat-noname", from_name="", healthy=True)})

    sk_live = segment_key(p_onepercompanyA, by_id["co-live-1"])[0]
    sk_icp = segment_key(p_icp, by_id["co-icp"])[0]
    sk_unrouted = segment_key(p_unrouted, by_id["co-unrouted"])[0]
    sk_dead = segment_key(p_dead, by_id["co-dead"])[0]
    sk_missingvar = segment_key(p_missingvar, by_id["co-missingvar"])[0]
    sk_li_missingvar = segment_key(p_li_missingvar, by_id["co-li-missingvar"])[0]
    sk_li_unrendered = segment_key(p_li_unrendered, by_id["co-li-unrendered"])[0]
    sk_li_notelong = segment_key(p_li_notelong, by_id["co-li-notelong"])[0]
    sk_li_country = segment_key(p_li_country, by_id["co-li-country"])[0]
    sk_li_seatpace = segment_key(p_li_seatpace, by_id["co-li-seatpace"])[0]

    routing = {
        sk_live: ["cid-a"],
        sk_icp: ["cid-a"],
        # A campaign that EXISTS but is Completed (status 3) — the segment's
        # only offer fails the campaign gate, same as if no campaign existed
        # at all, but exercised here through a real judge_campaign failure
        # rather than a bare "not found". (Draft, status 0, no longer fails
        # pre-flight as of 2026-09-15 — it flags
        # `preflight:draft_needs_activation` instead — so a genuinely
        # non-sendable status is what this fixture needs.)
        sk_dead: ["cid-dead"],
        sk_missingvar: {"campaigns": ["cid-a"], "require": ["custom_missing_field"]},
        # sk_unrouted intentionally absent -> route:unrouted_segment
        sk_li_missingvar: ["cid-li-missingvar"],
        sk_li_unrendered: ["cid-li-unrendered"],
        sk_li_notelong: ["cid-li-notelong"],
        sk_li_country: ["cid-li-country"],
        sk_li_seatpace: ["cid-li-seatpace"],
        CHANNELS_KEY: {
            "cid-li-missingvar": "LinkedIn", "cid-li-unrendered": "LinkedIn",
            "cid-li-notelong": "LinkedIn", "cid-li-country": "LinkedIn",
            "cid-li-seatpace": "LinkedIn",
        },
        PERSON_CHANNEL_KEY: {
            "p-li-missingvar": "LinkedIn", "p-li-unrendered": "LinkedIn",
            "p-li-notelong": "LinkedIn", "p-li-country": "LinkedIn",
            "p-li-seatpace": "LinkedIn",
        },
    }

    d = Dispatcher(attio, inst, icp=_ICP, linkedin_provider=li_provider)
    report = d.execute(routing, write_run_report=False)

    check("dispatch run: never writes a report file", report["run_report"], None)
    check("dispatch run: balanced", report["balanced"], True)
    check("dispatch run: nothing unbalanced", report["unbalanced"], [])

    def find_stage(name):
        return next(s for s in report["ledger"] if s["name"] == name)

    def stopped_reasons(stage):
        out: dict = {}
        for row in stage["stopped"]:
            out.setdefault(row["reason"], []).append(row["id"])
        return out

    dispatch_stage = find_stage("dispatch")
    dr = stopped_reasons(dispatch_stage)
    # `dispatch:not_in_batch` cannot fire here: this routing carries no
    # `people` key, so the run is unbounded (the legacy hand-written-routing
    # path, which is exactly what this fixture is). Its own fixture — both
    # the bounded and the unbounded halves of the same 6-entry queue — is
    # `test_dispatch_batch_allowlist`.
    # `dispatch:waiting_for_heyreach` is retained in the closed vocabulary
    # only so committed run reports written before HeyReach retired
    # (2026-09-24) still parse — the same posture as `preflight:in_instantly`
    # below; `execute` emits `dispatch:waiting_for_linkedin` instead, so no
    # fixture here or anywhere else reaches the retired spelling.
    expected_dispatch = set(REASONS["dispatch"]) - {"dispatch:not_in_batch",
                                                    "dispatch:waiting_for_heyreach"}
    check("dispatch: every reachable reason has a fixture", set(dr), expected_dispatch)
    for reason, ids in dr.items():
        check(f"dispatch: {reason} lands once", len(ids), 1)
    # 14 real + 1 ghost + 5 WP6b gate people + 6 WPU9 rows (p-heldunknown,
    # the five p-li-* leads) = 26.
    check("dispatch: arrived", dispatch_stage["arrived"], 26)
    check("dispatch: passed", dispatch_stage["passed"], 23)

    route_stage = find_stage("route")
    rr = stopped_reasons(route_stage)
    check("route: every reason has a fixture", set(rr), set(REASONS["route"]))
    for reason, ids in rr.items():
        check(f"route: {reason} lands once", len(ids), 1)
    check("route: arrived", route_stage["arrived"], 23)
    # All 6 new WPU9 rows have a live, `ok` campaign for their own segment
    # and channel, so all 6 pass route — the only two stops (p-unrouted,
    # p-dead) are unchanged from before WPU9.
    check("route: passed", route_stage["passed"], 21)

    preflight_stage = find_stage("preflight")
    pr = stopped_reasons(preflight_stage)
    # `preflight:email` never reaches this path (stage 1's `_email_ok` filter
    # already removed anyone it would catch — its own fixture is
    # `test_ledger_preflight_email_code`). `gate:lead_cap` is structurally
    # incompatible with a "every code lands exactly once" shared fixture: it
    # is a whole-BATCH refusal by design (decisions.md), so the moment it
    # fires it swallows every other code in the run rather than landing on
    # one row — its own dedicated fixture is `test_preflight.py`'s lead-cap
    # unit, which is exactly where "every lead fails" belongs. `gate:catch_
    # all_cap` is reachable now (WP6b review fix), but not fixtured on THIS
    # shared path for the same reason noted above it isn't fixtured in
    # `test_ledger_dispatch_stations` — see `test_preflight.
    # test_gate_fixture_all_codes_reachable` for its dedicated fixture.
    # `gate:account_cap` and `gate:slice_active` (review fix, 2026-09-15:
    # `judge_lead` now checks `AccountView.at_cap`/`slice_is_active` on a
    # fillable — Available or In-sequence-with-room — account) need a
    # company with 4 real active enrollments, or two people sharing a
    # `slice`, to reach through this fixture's real `account_state.
    # account_view` computation; that's fixture weight this shared path
    # doesn't carry for any of its other codes either. Their dedicated,
    # hand-built-`AccountView` fixture is `test_preflight.
    # test_gate_fixture_all_codes_reachable` (also
    # `test_judge_lead_account_cap_and_slice_active`).
    # `preflight:account_cap` (`judge_batch`'s own same-run bookkeeping,
    # replacing `one_per_company`) needs 5 people at one company to reach —
    # more fixture weight than this shared path carries for any other code;
    # its dedicated fixture is `test_preflight.
    # test_judge_batch_account_cap_and_slice_collision`.
    # `preflight:slice_collision` DOES reach through this path: p-onepercompanyA/B
    # share a slice at co-live-1.
    # `preflight:in_instantly` is retained in the closed vocabulary only so
    # historical reports (written before the WP15 in_campaign rename) still
    # parse; `judge_lead` deliberately never emits it any more, so no
    # fixture here or anywhere else reaches it.
    # WPL2 (2026-09-16): the four LinkedIn codes — `preflight:
    # no_seat`, `preflight:sequence_missing` (campaign-level facts, only
    # reachable through a LinkedIn-channel campaign), `preflight:
    # no_profile_url` (LinkedIn-only — an Email lead is never judged
    # against it), and `preflight:do_not_contact` (channel-blind, but a
    # dedicated do_not_contact person is fixture weight this all-Email path
    # doesn't carry for anything else either) — need a routed LinkedIn
    # channel to reach at all. Their dedicated fixture is
    # `test_wpl2_preflight_codes_reachable`.
    # WPU9 (2026-09-19): the other five LinkedIn codes DO now reach
    # through this path — `p-li-missingvar/-unrendered/-notelong/-country/
    # -seatpace`, each its own segment routed to its own LinkedIn campaign
    # (`li_provider`, a `_FakeUnipile`; every LinkedIn lead gets the render
    # and country gates, the LinkedIn engine being the only provider) —
    # unlike the four WPL2 codes just above, which need no_seat/no-profile-
    # url/do_not_contact facts this shared fixture carries no other weight
    # for. `account_views` IS fetched on this path (unlike `test_preflight.
    # _build_gate_fixture`'s batch 4, which leaves it `None` on purpose) —
    # each new company is otherwise untouched by any enrollment, so
    # `fetch_account_views` resolves it 'Available' and no account-state
    # code outranks the one code each row exists to prove.
    expected_preflight = (set(REASONS["preflight"])
                          - {"preflight:email", "gate:lead_cap", "gate:catch_all_cap",
                             "gate:account_cap", "gate:slice_active", "preflight:account_cap",
                             "preflight:in_instantly", "preflight:no_seat",
                             "preflight:sequence_missing", "preflight:no_profile_url",
                             "preflight:do_not_contact",
                             # 2026-10-12: its dedicated fixture is
                             # `test_greeting_first_name_at_dispatch`.
                             "preflight:no_first_name"})
    check("preflight: every reachable reason has a fixture", set(pr), expected_preflight)
    for reason, ids in pr.items():
        check(f"preflight: {reason} lands once", len(ids), 1)
    # 15 original + 6 WPU9 rows (p-heldunknown passes preflight clean, the
    # five p-li-* leads each stop under their own new code) = 21 arrived;
    # only p-heldunknown of the six clears preflight, so passed grows by 1.
    check("preflight: arrived", preflight_stage["arrived"], 21)
    check("preflight: passed", preflight_stage["passed"], 6)

    push_stage = find_stage("push")
    pu = stopped_reasons(push_stage)
    # `dispatch:pilot_cap` needs `execute(..., max_push=N)`, which this
    # shared, no-cap fixture never passes — its own dedicated fixture is
    # `test_dispatch_max_push`. The R4/R7 holds (2026-10-05) need a routing
    # that carries `person_vars`, which this legacy-shaped fixture never
    # does; their dedicated fixtures are `test_person_vars` and `test_review`.
    # The per-lead codes (sales hook x magnet, 2026-10-26) need a per-lead
    # campaign, a review report and a read-back: their dedicated fixtures
    # are in `test_sales_dispatch`.
    check("push: every reachable reason has a fixture", set(pu),
          set(REASONS["push"]) - {"dispatch:pilot_cap", "push:fact_expired",
                                  "push:review_pending", "push:review_rejected",
                                  "push:per_lead_invalid", "push:magnet_already_sent",
                                  "push:per_lead_stale", "push:campaign_retired",
                                  "push:readback_paused"})
    for reason, ids in pu.items():
        check(f"push: {reason} lands once", len(ids), 1)
    # 5 original + 1 WPU9 row (p-heldunknown, the only one of the six new
    # WPU9 rows to clear preflight and reach push) = 6.
    check("push: arrived", push_stage["arrived"], 6)
    check("push: passed (the one clean route)", push_stage["passed"], 1)

    # The ledger is a second, itemised view of the exact same decisions —
    # the legacy tallies must read the same as they did before the retrofit.
    check("legacy counters unchanged by the retrofit",
          (report["unrouted_people"], report["held_preflight"],
           report["already_in_instantly"], report["exhausted_use_cases"],
           report["held_missing_variables"], report["already_enrolled"],
           report["routed"]),
          # held_preflight: 4 original + 5 WP6b gate:* codes + 5 WPU9
          # LinkedIn/Unipile codes.
          (2, 14, 1, 1, 1, 1, 1))


def test_dispatch_required_variables() -> None:
    """THE DEFECT (2026-09-15, `runs/2026-09-15-allowlist-dry.json`).

    The Campaigns tab and the live copy name variables the way INSTANTLY
    renders them - {{firstName}}, {{companyName}}, {{location}} - but the
    push guard checked those names against `segment.flatten`'s ATTIO slugs
    (`name`, `company_name`, `primary_location`). All 21 routable leads of
    that run were held `push:missing_variable` on `firstName, companyName`:
    two fields every push had been sending all along as Instantly's built-in
    lead fields. The mirror image was worse and silent - a copy writing
    {{location}} rendered a hole with the guard perfectly satisfied, because
    no custom variable of that name was ever sent.

    The fix is one resolver over the PAYLOAD, which is the only thing
    Instantly ever sees.
    """
    from .dispatch import (Dispatcher, lead_payload, missing_required,
                           resolve_required, segment_key)

    def with_place(record: dict, *, locality=None, region=None) -> dict:
        """Attio's `primary_location` is a location attribute; `locality` and
        `region` are the two fields the copy could ever want."""
        entry = {}
        if locality:
            entry["locality"] = locality
        if region:
            entry["region"] = region
        record["values"]["primary_location"] = [entry]
        return record

    # ── the resolver itself ──────────────────────────────────────────────
    dana = _person("p-dana", "Dana", "Whitfield", "dana@one.com", company="c-1")
    radius = _company("c-1", name="Radius Properties")
    payload = lead_payload(dana, radius)

    check("payload: built-in fields are Instantly's own names",
          (payload["first_name"], payload["last_name"], payload["company_name"],
           payload["email"]),
          ("Dana", "Whitfield", "Radius Properties", "dana@one.com"))
    # THE BUG, at its smallest: these two names resolve, and the old guard
    # said they did not.
    check("firstName resolves to the built-in first_name",
          resolve_required(payload, "firstName"), "Dana")
    check("companyName resolves to the built-in company_name",
          resolve_required(payload, "companyName"), "Radius Properties")
    check("lastName and email resolve too",
          (resolve_required(payload, "lastName"), resolve_required(payload, "email")),
          ("Whitfield", "dana@one.com"))
    check("a normal person is short of nothing",
          missing_required(payload, ["firstName", "companyName"]), [])
    # Anything else is matched on the EXACT spelling of the custom variable.
    check("a custom variable resolves by its exact spelling",
          resolve_required(payload, "outreach_hook"), "saw your talk")
    check("a name nobody sends is missing",
          missing_required(payload, ["firstName", "no_such_fact"]), ["no_such_fact"])
    # Add, never rename: every Attio slug is still on the payload beside the
    # Instantly-facing names.
    check("Attio slugs survive untouched",
          (payload["custom_variables"].get("company_name"),
           payload["custom_variables"].get("name")),
          ("Radius Properties", "Dana Whitfield"))

    # ── Review fix (2026-09-16): the Smartlead-spelled copy names ────────
    # WP12's `copy_doc.VAR_RENAMES` rewrote every Smartlead campaign's copy
    # to `{{first_name}}`/`{{last_name}}`/`{{company_name}}` — Instantly's
    # OWN facts, under Smartlead's OWN spelling. `BUILTIN_VARS` only ever
    # knew Instantly's spellings, so these fell through to
    # `custom_variables` (which never carries `first_name`/`last_name` —
    # `segment.flatten` only ever emits the Attio slug `name`, one combined
    # string) and read as missing on every routed Smartlead lead.
    check("first_name/last_name (Smartlead spelling) resolve to the same facts",
          (resolve_required(payload, "first_name"), resolve_required(payload, "last_name")),
          ("Dana", "Whitfield"))
    check("company_name (Smartlead spelling, same word as the Attio slug) resolves",
          resolve_required(payload, "company_name"), "Radius Properties")
    check("a normal person is short of nothing under the Smartlead spelling either",
          missing_required(payload, ["first_name", "last_name", "company_name"]), [])
    # The same gap in `CUSTOM_VAR_ALIASES` (mirrors `smartlead.
    # PROMOTED_FIELDS`'s own candidate spellings, see its docstring): a
    # campaign referencing the Smartlead-promoted name for a fact that only
    # ever arrived under one of the other candidate keys. Built directly on
    # `custom_variables` rather than a real Attio record, since the point
    # under test is the alias table's own candidate matching, not any one
    # attribute's real schema slug.
    promoted_payload = lead_payload(dana, radius, variables={
        "company_domain": "acme.example.com",
        "linkedin": "https://www.linkedin.com/in/dana",
        "phone": "+15550001111",
    })
    check("website resolves via the company_domain candidate",
          resolve_required(promoted_payload, "website"), "acme.example.com")
    check("linkedin_profile resolves via the linkedin candidate",
          resolve_required(promoted_payload, "linkedin_profile"),
          "https://www.linkedin.com/in/dana")
    check("phone_number resolves via the phone candidate",
          resolve_required(promoted_payload, "phone_number"), "+15550001111")
    check("the first candidate present wins over a later one",
          resolve_required(lead_payload(dana, radius, variables={
              "website": "already-first-class.example.com",
              "company_domain": "should-not-win.example.com"}), "website"),
          "already-first-class.example.com")

    # ── {{location}}: person first, then company, then nothing ───────────
    denver = with_place(_company("c-loc", name="Radius Properties"), locality="Denver")
    check("location falls back to the company's city",
          resolve_required(lead_payload(dana, denver), "location"), "Denver")
    at_home = with_place(_person("p-home", "Rae", "Kim", "rae@two.com", company="c-loc"),
                         locality="Boulder")
    check("the person's own city wins over the company's",
          resolve_required(lead_payload(at_home, denver), "location"), "Boulder")
    only_region = with_place(_company("c-region", name="Beacon Realty"), region="Colorado")
    check("region stands in when Attio holds no city",
          resolve_required(lead_payload(dana, only_region), "location"), "Colorado")
    check("no location anywhere resolves to empty",
          resolve_required(lead_payload(dana, _company("c-2")), "location"), "")
    check("the Attio slug is still emitted beside the alias",
          lead_payload(dana, denver)["custom_variables"].get("company_primary_location"),
          "Denver")

    # ── the same rule, all the way through `execute` ─────────────────────
    class _CapturingInstantly(_FakeInstantly):
        """Records the body every push would send, dry run included - the
        point of the fix is what the payload CONTAINS, not whether it flew."""

        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.pushed: list = []

        def add_lead(self, cid, lead):
            self.pushed.append((cid, lead))
            return super().add_lead(cid, lead)

    def plain_campaign(cid="cid-a", token="podcast-invite"):
        """Copy with no {{outreach_hook}} in it, so the hook gate stays out
        of the way of the variable guard."""
        c = _campaign(id=cid, name=f"Podcast/l4/owner/11-250/{token}")
        for step in c["sequences"][0]["steps"]:
            for v in step["variants"]:
                v["body"] = "plain copy for {{firstName}}"
        return c

    def run(people, companies, require, campaign=None):
        camp = campaign or plain_campaign()
        attio = _FakeAttio(people, companies, (), dry_run=True)
        inst = _CapturingInstantly({"cid-a": camp}, membership={}, dry_run=True)
        key = segment_key(people[0], companies[0])[0]
        routing = {key: {"campaigns": ["cid-a"], "require": require}}
        return Dispatcher(attio, inst, icp=_ICP).execute(
            routing, write_run_report=False), inst

    def stops(report, stage_name):
        stage = next(s for s in report["ledger"] if s["name"] == stage_name)
        return [(row["id"], row["reason"], row["detail"]) for row in stage["stopped"]]

    # 1. The live case, the one that held 21 of 21: a normal person, the tab
    #    asking for `firstName, companyName`. Nobody is short of anything.
    report, inst = run([dana], [radius], ["companyName", "firstName"])
    check("tab names: nobody held, the lead goes",
          (report["routed"], report["held_missing_variables"], stops(report, "push")),
          (1, 0, []))
    check("tab names: the push carries them as built-in fields",
          {k: v for k, v in inst.pushed[0][1].items() if k != "custom_variables"},
          {"email": "dana@one.com", "first_name": "Dana", "last_name": "Whitfield",
           "company_name": "Radius Properties"})

    # 2. {{location}} from the COMPANY when the person has none of their own.
    d2 = _person("p-dana", "Dana", "Whitfield", "dana@one.com", company="c-loc")
    report, inst = run([d2], [denver], ["location"])
    check("location: resolved from the company, lead goes",
          (report["routed"], report["held_missing_variables"]), (1, 0))
    check("location: and it is actually SENT, under that name",
          inst.pushed[0][1]["custom_variables"].get("location"), "Denver")

    # 3. Neither side holds one: held, and the detail names the variable so
    #    the report says which fact to go and get.
    beacon = _company("c-empty", name="Beacon Realty")
    d3 = _person("p-dana", "Dana", "Whitfield", "dana@one.com", company="c-empty")
    report, inst = run([d3], [beacon], ["location"])
    check("location: missing everywhere is a hold",
          (report["routed"], report["held_missing_variables"],
           report["missing_variables"]),
          (0, 1, {"location": 1}))
    check("location: the stop names the variable",
          stops(report, "push"), [("p-dana", "push:missing_variable", "location")])
    check("location: nothing was pushed", inst.pushed, [])

    # 4. A required {{outreach_hook}} the person has not got is ONE hold, at
    #    the pre-flight gate, never a second `push:missing_variable` for the
    #    same absent fact - both halves now ask `resolve_required`.
    hookless = _person("p-nohook", "Dana", "Whitfield", "dana@one.com",
                       company="c-1", hook=None)
    report, inst = run([hookless], [radius], ["outreach_hook"],
                       campaign=_campaign(id="cid-a"))     # copy DOES use the hook
    check("hook: held once, at pre-flight",
          (report["routed"], report["held_preflight"], report["held_missing_variables"]),
          (0, 1, 0))
    every_stop = [(rid, reason) for stage in report["ledger"]
                  for rid, reason, _ in stops(report, stage["name"])]
    check("hook: the person stops exactly once in the whole run",
          every_stop, [("p-nohook", "preflight:hook")])


def test_dispatch_required_from_copy() -> None:
    """THE DEFECT, one level up from `test_dispatch_required_variables`
    (campaign-copy-review-2026-09-15.md): the Campaigns tab's declared
    Required list is not the whole truth of what a lead needs — the copy's
    own {{variables}} are. Several sales rows use {{location}} or
    {{firstName}} in copy without listing them as required, so the OLD
    guard (tab names only) was satisfied while the send still had a hole.

    The fix: a campaign's real Required set is the tab's `require` UNION
    what its copy references (`preflight.copy_required_vars`), minus
    Instantly-side tokens that render themselves and were never lead facts
    — `{{accountSignature}}` (the sending account's own signature) and
    `{{RANDOM | a | b}}` (spintax). `report.preflight.campaigns[cid].
    required_from_copy` names exactly what the union added that the tab did
    not already declare, so the tab can be corrected later.
    """
    from .dispatch import Dispatcher, segment_key
    from .preflight import copy_required_vars

    # ── the pure function: Instantly-side tokens never become requirements ──
    camp = _campaign(id="cid-loc", name="Ops/l3/ops-leader/11-250/triage-escalation")
    for step in camp["sequences"][0]["steps"]:
        for v in step["variants"]:
            v["body"] = ("{{RANDOM | Hi | Hey}} {{firstName}}, a PM company "
                        "in {{location}}. {{accountSignature}}")
    check("copy_required_vars: accountSignature and RANDOM spintax excluded",
          copy_required_vars(camp), {"firstName", "location"})

    # ── the same rule, all the way through `execute` ────────────────────────
    def run(people, companies, require):
        attio = _FakeAttio(people, companies, (), dry_run=True)
        inst = _FakeInstantly({"cid-loc": camp}, membership={}, dry_run=True)
        key = segment_key(people[0], companies[0])[0]
        routing = {key: {"campaigns": ["cid-loc"], "require": require}}
        return Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)

    def stops(report, stage_name):
        stage = next(s for s in report["ledger"] if s["name"] == stage_name)
        return [(row["id"], row["reason"], row["detail"]) for row in stage["stopped"]]

    # 1. The tab declares only `firstName`; the copy also needs {{location}}.
    #    Nobody has one anywhere -> held, naming the fact the tab missed.
    beacon = _company("c-nolocation", name="Beacon Realty")
    dana = _person("p-dana", "Dana", "Whitfield", "dana@one.com", company="c-nolocation")
    report = run([dana], [beacon], ["firstName"])
    check("under-declared tab: held push:missing_variable, nothing routed",
          (report["routed"], report["held_missing_variables"]), (0, 1))
    check("under-declared tab: the stop names location, not firstName",
          stops(report, "push"), [("p-dana", "push:missing_variable", "location")])

    # 2. Same tab, same campaign — but the COMPANY carries a primary_location.
    #    The union is satisfied (`location` resolves from the company) and
    #    the lead goes, exactly as the guard intends.
    denver = _company("c-denver", name="Radius Properties")
    denver["values"]["primary_location"] = [{"locality": "Denver"}]
    d2 = _person("p-dana2", "Dana", "Whitfield", "dana2@one.com", company="c-denver")
    report = run([d2], [denver], ["firstName"])
    check("location resolved from the company: the lead goes",
          (report["routed"], report["held_missing_variables"]), (1, 0))

    # 3. `required_from_copy` on the run report: exactly what the copy
    #    needed that the tab did not already declare — `location` only,
    #    never `firstName` (already in the tab) and never the two
    #    Instantly-side tokens.
    check("required_from_copy names the tab's gap",
          report["preflight"]["campaigns"]["cid-loc"]["required_from_copy"],
          ["location"])


def test_dispatch_batch_allowlist() -> None:
    """The 25-account rule, enforced at dispatch (decisions.md 2026-09-15).

    The defect this locks: the planner picks 25 accounts and at most 4 people
    each, but dispatch's population is the WHOLE Campaign queue and routing
    is by SEGMENT — so every queued person sharing a segment key with a pick
    rode along (791 people on a 25-account batch, found on the 2026-09-15 dry
    loop). One 6-entry queue, run twice:

      routing WITH `people` naming 2 of them  -> exactly 2 routed, the other
        4 stopped `dispatch:not_in_batch`, ledger balanced
      the SAME routing without `people`       -> all 6 routed, as before

    Plus the third case the report has to make visible: an allowlisted pick
    that is not in the queue at all. Dispatch never enqueues anyone, so the
    only honest answer is to name it — `picks_not_in_queue`, the dispatch-side
    twin of the planner's own `fill:not_in_queue` flag.
    """
    from .dispatch import Dispatcher, segment_key

    # Six people, six DIFFERENT companies (so pre-flight's one-per-company
    # rule can't hold five of them and confuse the count) but identical
    # niche/size/seniority/role_type — therefore one shared segment key,
    # which is the whole point: segment routing alone cannot tell them apart.
    companies = [_company(f"co-batch-{i}") for i in range(1, 7)]
    people = [_person(f"p-batch-{i}", f"First{i}", f"Last{i}",
                      f"batch{i}@x.example", company=f"co-batch-{i}")
              for i in range(1, 7)]
    by_id = {c["id"]["record_id"]: c for c in companies}
    sk = segment_key(people[0], by_id["co-batch-1"])[0]

    def run(routing):
        attio = _FakeAttio(people, companies, [], dry_run=True)
        inst = _FakeInstantly({"cid-a": _campaign(id="cid-a")}, dry_run=True)
        return Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)

    # ---------------------------------------------------- bounded (the fix)
    bounded = run({sk: ["cid-a"], "people": ["p-batch-2", "p-batch-5"]})
    check("allowlist: balanced", bounded["balanced"], True)
    check("allowlist: nothing unbalanced", bounded["unbalanced"], [])
    check("allowlist: batch size reported", bounded["batch_people"], 2)
    check("allowlist: only the batch routed", bounded["routed"], 2)
    check("allowlist: the rest left for a later batch", bounded["not_in_batch"], 4)
    check("allowlist: no pick missing from the queue", bounded["picks_not_in_queue"], [])

    def stage(report, name):
        return next(s for s in report["ledger"] if s["name"] == name)

    d_stage = stage(bounded, "dispatch")
    check("allowlist: every queue entry still arrives", d_stage["arrived"], 6)
    check("allowlist: only the batch passes stage 1", d_stage["passed"], 2)
    not_in_batch = sorted(r["id"] for r in d_stage["stopped"]
                          if r["reason"] == "dispatch:not_in_batch")
    check("allowlist: the four non-picks stop under the new code", not_in_batch,
          ["p-batch-1", "p-batch-3", "p-batch-4", "p-batch-6"])
    check("allowlist: nothing else stopped at dispatch",
          {r["reason"] for r in d_stage["stopped"]}, {"dispatch:not_in_batch"})
    check("allowlist: route arrives only the batch", stage(bounded, "route")["arrived"], 2)
    check("allowlist: push passes only the batch", stage(bounded, "push")["passed"], 2)
    check("allowlist: pushes are the batch's",
          sorted(bounded["by_campaign"]["cid-a"].keys()), ["name", "routed"])

    # ------------------------------------------- unbounded (legacy routing)
    legacy = run({sk: ["cid-a"]})
    check("no allowlist: unchanged, all six routed", legacy["routed"], 6)
    check("no allowlist: balanced", legacy["balanced"], True)
    check("no allowlist: the key is absent, not empty", legacy["batch_people"], None)
    check("no allowlist: nothing stopped as not_in_batch", legacy["not_in_batch"], 0)
    check("no allowlist: stage 1 passes everyone",
          stage(legacy, "dispatch")["passed"], 6)

    # -------------------------------------- a pick that never hit the queue
    missing = run({sk: ["cid-a"], "people": ["p-batch-2", "p-never-queued"]})
    check("missing pick: named in the report", missing["picks_not_in_queue"],
          ["p-never-queued"])
    check("missing pick: balanced anyway", missing["balanced"], True)
    check("missing pick: only the queued one routed", missing["routed"], 1)
    check("missing pick: nobody was enqueued",
          [r for r in missing["ledger"] if r["name"] == "dispatch"][0]["arrived"], 6)

    # An empty allowlist is a real answer ("the planner picked nobody"), not
    # the absent key — it must never be read as "route the whole queue".
    empty = run({sk: ["cid-a"], "people": []})
    check("empty allowlist: nobody routed", empty["routed"], 0)
    check("empty allowlist: whole queue left for later", empty["not_in_batch"], 6)
    check("empty allowlist: balanced", empty["balanced"], True)


def test_dispatch_push_failed_rollback() -> None:
    """The 2026-09-15 defect, proven live in `tools/ingest/runs/
    2026-09-15-cohort-go.json`: `_enroll_and_push` writes the enrollment row
    BEFORE the provider push. When the push fails for everyone, both the
    enrollment rows and the companies' apparent busy state used to stay
    behind with nothing ever sent. `execute`'s rollback pass now compensates
    in the same run: 3 people on 2 companies (one company holds 2 of them),
    every push rejected -> 3 enrollments closed as never-sent, both
    companies restored to their prior sweep_state, `push:rolled_back`
    flagged on every one of them, ledger still balanced."""
    from .dispatch import PUSH_FAILED_ENROLLMENT_OUTCOME, Dispatcher, segment_key

    co_a = _company("co-roll-a", sweep_state="Available")
    co_b = _company("co-roll-b", sweep_state="Available")
    p1 = _person("p-roll-1", "One", "Fail", "one@roll.example", company="co-roll-a")
    p2 = _person("p-roll-2", "Two", "Fail", "two@roll.example", company="co-roll-a")
    p3 = _person("p-roll-3", "Three", "Fail", "three@roll.example", company="co-roll-b")
    people = [p1, p2, p3]
    sk = segment_key(p1, co_a)[0]
    routing = {sk: ["cid-a"]}

    def stage(report, name):
        return next(s for s in report["ledger"] if s["name"] == name)

    attio = _FakeAttio(people, [co_a, co_b], [], dry_run=False)
    inst = _RejectingInstantly(
        {"cid-a": _campaign(id="cid-a")}, dry_run=False,
        reject={"one@roll.example", "two@roll.example", "three@roll.example"})
    report = Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)

    check("rollback: balanced", report["balanced"], True)
    check("rollback: nothing unbalanced", report["unbalanced"], [])
    check("rollback: nobody routed", report["routed"], 0)
    check("rollback: three enrollments closed", report["rollbacks"]["enrollments_closed"], 3)
    check("rollback: two accounts restored", report["rollbacks"]["accounts_restored"], 2)
    check("rollback: no rollback failures", report["rollbacks"]["failures"], [])

    push_stage = stage(report, "push")
    check("rollback: all three stopped push:failed",
          sorted(r["id"] for r in push_stage["stopped"] if r["reason"] == "push:failed"),
          ["p-roll-1", "p-roll-2", "p-roll-3"])
    rolled_back = sorted(f["id"] for f in push_stage["flags"] if f["reason"] == "push:rolled_back")
    check("rollback: all three flagged push:rolled_back", rolled_back,
          ["p-roll-1", "p-roll-2", "p-roll-3"])
    check("rollback: no rollback_failed flags",
          [f for f in push_stage["flags"] if f["reason"] == "push:rollback_failed"], [])

    merges = {(obj, rid): v for obj, rid, v in attio.merges}
    check("rollback: every enrollment closed to the schema's never-sent outcome", merges, {
        ("campaign_enrollments", "enr-new-p-roll-1"): {"outcome": PUSH_FAILED_ENROLLMENT_OUTCOME},
        ("campaign_enrollments", "enr-new-p-roll-2"): {"outcome": PUSH_FAILED_ENROLLMENT_OUTCOME},
        ("campaign_enrollments", "enr-new-p-roll-3"): {"outcome": PUSH_FAILED_ENROLLMENT_OUTCOME},
        ("companies", "co-roll-a"): {"sweep_state": "Available"},
        ("companies", "co-roll-b"): {"sweep_state": "Available"},
    })


def test_dispatch_push_failed_rollback_mixed_company() -> None:
    """One person's push succeeds where a colleague at the SAME company
    fails: the account is legitimately busy now (decisions.md: up to
    `ACCOUNT_CAP` people per account) — the restore must leave it alone —
    while the failed person's own enrollment still closes as never-sent."""
    from .dispatch import PUSH_FAILED_ENROLLMENT_OUTCOME, Dispatcher, segment_key

    co = _company("co-mix", sweep_state="Available")
    p_ok = _person("p-mix-ok", "Ok", "Sender", "ok@mix.example", company="co-mix")
    p_bad = _person("p-mix-bad", "Bad", "Sender", "bad@mix.example", company="co-mix")
    people = [p_ok, p_bad]
    sk = segment_key(p_ok, co)[0]
    routing = {sk: ["cid-a"]}

    attio = _FakeAttio(people, [co], [], dry_run=False)
    inst = _RejectingInstantly({"cid-a": _campaign(id="cid-a")}, dry_run=False,
                               reject={"bad@mix.example"})
    report = Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)

    check("mixed: balanced", report["balanced"], True)
    check("mixed: one routed", report["routed"], 1)
    check("mixed: only the failed enrollment closed",
          report["rollbacks"]["enrollments_closed"], 1)
    check("mixed: no account restored — the company is legitimately busy",
          report["rollbacks"]["accounts_restored"], 0)
    check("mixed: company sweep_state never touched",
          [m for m in attio.merges if m[0] == "companies"], [])
    check("mixed: only the failed person's enrollment merged",
          [m for m in attio.merges if m[0] == "campaign_enrollments"],
          [("campaign_enrollments", "enr-new-p-mix-bad",
            {"outcome": PUSH_FAILED_ENROLLMENT_OUTCOME})])


def test_dispatch_push_failed_rollback_write_fails() -> None:
    """The compensation write itself can fail (an Attio outage mid-close).
    `push:rollback_failed` records that without masking the original
    `push:failed` reason — a flag never touches `balance()`, so the ledger
    stays balanced regardless of whether the compensation succeeded."""
    from .dispatch import Dispatcher, segment_key

    co = _company("co-rbf", sweep_state="Available")
    p = _person("p-rbf", "Rob", "Fail", "rbf@x.example", company="co-rbf")
    sk = segment_key(p, co)[0]
    routing = {sk: ["cid-a"]}

    attio = _FakeAttio([p], [co], [], dry_run=False, fail_merge_ids={"enr-new-p-rbf"})
    inst = _RejectingInstantly({"cid-a": _campaign(id="cid-a")}, dry_run=False,
                               reject={"rbf@x.example"})
    report = Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)

    check("rollback fail: balanced anyway", report["balanced"], True)
    check("rollback fail: nothing unbalanced", report["unbalanced"], [])
    check("rollback fail: enrollment not counted closed", report["rollbacks"]["enrollments_closed"], 0)
    check("rollback fail: one failure recorded", len(report["rollbacks"]["failures"]), 1)
    # The account restore is a SEPARATE write from the enrollment close and
    # is not blocked by that write's own failure.
    check("rollback fail: account restore unaffected", report["rollbacks"]["accounts_restored"], 1)

    push_stage = next(s for s in report["ledger"] if s["name"] == "push")
    stopped = {r["id"]: r["reason"] for r in push_stage["stopped"]}
    check("rollback fail: original push:failed reason kept", stopped.get("p-rbf"), "push:failed")
    flags = [f["reason"] for f in push_stage["flags"] if f["id"] == "p-rbf"]
    check("rollback fail: flagged push:rollback_failed, never push:rolled_back",
          flags, ["push:rollback_failed"])


def test_dispatch_add_lead_refused_rolls_back() -> None:
    """Bug sweep 2026-10-09 #30: a provider that answers `add_lead` with
    False (Smartlead's 2xx refusal: blocked, unsubscribed, already in
    another campaign) is a failed push, never a sent one. The refused
    person stops `push:failed`, the enrollment closes never-sent, and their
    queue entry stays; the colleague who landed is routed as before."""
    from .dispatch import PUSH_FAILED_ENROLLMENT_OUTCOME, Dispatcher, segment_key

    class _RefusingInstantly(_FakeInstantly):
        def add_lead(self, cid, lead):
            if lead["email"] == "no@refuse.example":
                return False
            return super().add_lead(cid, lead)

    co = _company("co-refuse", sweep_state="Available")
    p_ok = _person("p-refuse-ok", "Ok", "Lands", "ok@refuse.example", company="co-refuse")
    p_no = _person("p-refuse-no", "No", "Refused", "no@refuse.example", company="co-refuse")
    routing = {segment_key(p_ok, co)[0]: ["cid-a"]}
    log: list = []
    attio = _FakeAttio([p_ok, p_no], [co], [], dry_run=False, log=log)
    inst = _RefusingInstantly({"cid-a": _campaign(id="cid-a")}, dry_run=False, log=log)
    report = Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)

    check("refused: balanced", report["balanced"], True)
    check("refused: only the one that landed is routed", report["routed"], 1)
    push_stage = next(s for s in report["ledger"] if s["name"] == "push")
    stopped = {r["id"]: r["reason"] for r in push_stage["stopped"]}
    check("refused: stopped push:failed", stopped.get("p-refuse-no"), "push:failed")
    check("refused: flagged push:rolled_back",
          [f["reason"] for f in push_stage["flags"] if f["id"] == "p-refuse-no"],
          ["push:rolled_back"])
    check("refused: the enrollment closes never-sent",
          [m for m in attio.merges if m[0] == "campaign_enrollments"],
          [("campaign_enrollments", "enr-new-p-refuse-no",
            {"outcome": PUSH_FAILED_ENROLLMENT_OUTCOME})])
    check("refused: only the landed person leaves the queue",
          [e for kind, e in log if kind == "delete"], ["e-p-refuse-ok"])


def test_dispatch_push_removes_every_queue_entry() -> None:
    """Bug sweep 2026-10-09 #31: a person the 09-15 double import queued
    twice is still one person to dispatch (one ledger row, one push), and
    a push removes BOTH entries, not one."""
    from .dispatch import Dispatcher, segment_key

    co = _company("co-dup", sweep_state="Available")
    p = _person("p-dup", "Bill", "Twice", "bill@dup.example", company="co-dup")
    routing = {segment_key(p, co)[0]: ["cid-a"]}
    log: list = []
    attio = _FakeAttio([p], [co], [], dry_run=False, log=log)
    attio.entries.append({"parent_record_id": "p-dup", "id": {"entry_id": "e-p-dup-2"}})
    inst = _FakeInstantly({"cid-a": _campaign(id="cid-a")}, dry_run=False, log=log)
    report = Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)

    check("dup entries: balanced", report["balanced"], True)
    check("dup entries: pushed once", [e for kind, e in log if kind == "add_lead"],
          ["bill@dup.example"])
    check("dup entries: both queue entries removed",
          sorted(e for kind, e in log if kind == "delete"), ["e-p-dup", "e-p-dup-2"])


def test_dispatch_push_failed_rollback_dry_run() -> None:
    """Dry run reports the same compensation counts but writes nothing —
    `attio.merges` stays empty, exactly like every other dispatch write."""
    from .dispatch import Dispatcher, segment_key

    co_a = _company("co-dry-a", sweep_state="Available")
    co_b = _company("co-dry-b", sweep_state="Available")
    p1 = _person("p-dry-1", "One", "Fail", "one@dry.example", company="co-dry-a")
    p2 = _person("p-dry-2", "Two", "Fail", "two@dry.example", company="co-dry-a")
    p3 = _person("p-dry-3", "Three", "Fail", "three@dry.example", company="co-dry-b")
    people = [p1, p2, p3]
    sk = segment_key(p1, co_a)[0]
    routing = {sk: ["cid-a"]}

    attio = _FakeAttio(people, [co_a, co_b], [], dry_run=True)
    inst = _RejectingInstantly(
        {"cid-a": _campaign(id="cid-a")}, dry_run=True,
        reject={"one@dry.example", "two@dry.example", "three@dry.example"})
    report = Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)

    check("dry rollback: balanced", report["balanced"], True)
    check("dry rollback: three enrollments counted closed (not written)",
          report["rollbacks"]["enrollments_closed"], 3)
    check("dry rollback: two accounts counted restored (not written)",
          report["rollbacks"]["accounts_restored"], 2)
    check("dry rollback: no rollback failures", report["rollbacks"]["failures"], [])
    check("dry rollback: no Attio merges actually happened", attio.merges, [])

    push_stage = next(s for s in report["ledger"] if s["name"] == "push")
    rolled_back = {f["id"] for f in push_stage["flags"] if f["reason"] == "push:rolled_back"}
    check("dry rollback: all three flagged push:rolled_back",
          rolled_back, {"p-dry-1", "p-dry-2", "p-dry-3"})


def test_ledger_preflight_email_code() -> None:
    """`preflight:email` never fires inside `execute()` — stage 1's
    `_email_ok` filter already removed anyone it would catch (proven by
    `test_ledger_dispatch_stations` never producing it). But
    `preflight.judge_lead` still emits the code, and the standalone
    `preflight` CLI (no upstream dispatch filter) can reach it, so it needs
    its own fixture."""
    from .ledger import Ledger
    from .preflight import Lead, judge_lead
    from .reasons import FLAGS, PREFLIGHT_PRECEDENCE, REASONS

    person = _person("p-bad-email", "Bad", "Email", "bad@x.example", verified="Bounced")
    lead = Lead(person=person, company=None, needs_hook=False, blocked=None)
    failures, _flags = judge_lead(lead, icp=_ICP, in_campaigns=set())
    check("judge_lead emits the email code", [c for c, _ in failures], ["email"])

    led = Ledger("ingest", vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = led.stage("preflight", input="route")
    stage.arrive(lead.record_id)
    precedence = {code: i for i, code in enumerate(PREFLIGHT_PRECEDENCE)}
    code, reason = sorted(failures, key=lambda f: precedence.get(f[0], 99))[0]
    stage.stop(lead.record_id, f"preflight:{code}", reason)
    check("preflight:email fixture balances", stage.balance(), None)
    check("preflight:email is the reason recorded",
          [s.reason for s in stage._stopped], ["preflight:email"])


def test_screen_running_campaign_second_variant() -> None:
    """`screen:running_campaign` has two independent ways to fire (module
    docstring in screen.py) and both need their own fixture, judged directly
    against `Screener.screen` rather than folded into the one-row-per-reason
    ledger walk in `test_ledger_ingest_stations` (which already covers the
    authoritative `running_campaign_ids` branch)."""
    from datetime import date

    from .screen import Screener

    p_stale = _person("p-screen-stale", "Fal", "Back", "fal@screen.example")
    enr_stale = {"id": {"record_id": "enr-stale"}, "values": {
        "person": [{"target_record_id": "p-screen-stale"}],
        "outcome": [{"option": {"title": "Active"}}],
        "last_contacted": [{"value": "2026-09-14"}]}}

    # No authoritative running_campaign_ids at all -> the stale-days fallback:
    # an Active row contacted today is treated as live.
    attio = _FakeLawAttio(enrollments=[enr_stale])
    screener = Screener(attio, running_campaign_ids=None, today=date(2026, 9, 14))
    check("screener uses the fallback when no authoritative set is given",
          screener.uses_fallback, True)
    verdict = screener.screen(p_stale, _company("co-stale-ok"))
    check("stale-days fallback blocks a just-contacted Active row",
          verdict.codes, ["screen:running_campaign"])
    check("stale-days fallback names how long ago", "0d ago" in verdict.reason, True)

    # The same row, ten days later with a 3-day stale window: no longer blocking.
    later = Screener(_FakeLawAttio(enrollments=[enr_stale]), running_campaign_ids=None,
                     today=date(2026, 9, 24))
    check("stale enrollment ages out and stops blocking",
          later.screen(p_stale, _company("co-stale-ok")).eligible, True)


def test_screen_running_campaign_smartlead_variant() -> None:
    """Review fix (2026-09-16): `_blocking_enrollment` used to read only
    `instantly_campaign_id` (and a since-retired LinkedIn vendor's id
    column) — a live Smartlead
    enrollment (WP15's `dispatch.ENROLLMENT_ID_SLUG` writes
    `smartlead_campaign_id` and never touches the Instantly column) fell
    through to `campaign_id = None` and never blocked, even against the
    authoritative `running_campaign_ids` branch. This is the exact
    provider WP15 cut the codebase over to — the regression this fixture
    locks in."""
    from .screen import Screener

    p = _person("p-screen-smartlead", "Sky", "Lark", "sky@screen.example")
    enr = {"id": {"record_id": "enr-smartlead"}, "values": {
        "person": [{"target_record_id": "p-screen-smartlead"}],
        "outcome": [{"option": {"title": "Active"}}],
        "smartlead_campaign_id": [{"value": "sl-live-campaign"}]}}

    screener = Screener(_FakeLawAttio(enrollments=[enr]),
                        running_campaign_ids={"sl-live-campaign"})
    verdict = screener.screen(p, _company("co-smartlead-ok"))
    check("a live Smartlead enrollment blocks re-entry",
          verdict.codes, ["screen:running_campaign"])
    check("the reason names the Smartlead campaign id",
          "sl-live-campaign" in verdict.reason, True)

    # The same row against a DIFFERENT running set never blocks — proves the
    # id is actually being compared, not just "any campaign id present".
    not_running = Screener(_FakeLawAttio(enrollments=[enr]),
                           running_campaign_ids={"sl-other-campaign"})
    check("a Smartlead enrollment in a campaign that isn't running never blocks",
          not_running.screen(p, _company("co-smartlead-ok")).eligible, True)


def test_screen_open_deal_company_variant() -> None:
    """`screen:open_deal` fires from either side — the person's own deal
    (covered in the ledger walk) or the company's, which needs its own
    fixture since a person with no deal of their own must still be blocked
    when their company is mid-negotiation."""
    from .screen import Screener

    person = _person("p-screen-deal-co", "Cam", "Rivera", "cam@screen.example")
    company = _company("co-open-deal")
    company["values"]["associated_deals"] = [{"target_record_id": "deal-co-1"}]

    screener = Screener(_FakeLawAttio(), running_campaign_ids=set())
    verdict = screener.screen(person, company)
    # The account-level state machine sees the same `associated_deals` fact
    # and calls it Engaged (account_state.account_view) — appended LAST, so
    # it never displaces `screen:open_deal` as codes[0] (what the queue
    # stage stops the row with), but it does legitimately widen the full
    # `codes` list now that both checks read the same company.
    check("company-side open deal blocks the person",
          verdict.codes, ["screen:open_deal", "screen:account_engaged"])
    check("what the queue stage stops the row with is still screen:open_deal (codes[0])",
          verdict.codes[0], "screen:open_deal")
    check("company-side open deal detail says which side",
          "company on an open deal" in verdict.reason, True)


def test_screen_slice_active_unclassified_pair() -> None:
    """WP6b review finding: an incoming candidate with no `slice` used to
    ALWAYS pass the distinct-slice rule, even against an account that
    already has an active person with no `slice` either — exactly the
    "four leasing managers, none classified yet" case decisions.md
    forbids, since most rows have no `outreach_track` yet and so never get
    a `slice` at all (tools/ingest/CLAUDE.md). `_account_codes` used to
    read `if candidate and view.slice_is_active(candidate)`, skipping the
    whole rule the moment the candidate's own slice was falsy, and
    `AccountView.active_slices` (account_state.py) drops any active person
    with a falsy slice before `screen.py` ever sees them either — so
    neither side of the comparison could ever see an unset slice. Fixed by
    `Screener._has_unclassified_active_person`, which reads the raw
    `people` fetch (cached alongside the `AccountView`) directly, since
    `active_slices` itself cannot be changed here (account_state.py is
    another unit's file). Only reachable through the real `_account_view`
    fetch path (`_FakeLawAttio`), not through `_account_view_fixture`'s
    direct injection, which never fetches `people` at all."""
    from datetime import date

    from .screen import Screener

    company = _company("co-unclassified")
    person = _person("p-unclassified-candidate", "Noor", "Kade", "noor@unclassified.example")
    check("the candidate itself carries no slice",
          "slice" in person["values"], False)

    account_people = {
        "co-unclassified": [_finder_account_person("existing-unclassified-1", slice_=None)],
    }
    account_enrollments = {
        "co-unclassified": [_finder_account_enrollment(
            "enr-unclassified-1", "existing-unclassified-1", last_contacted="2026-09-13")],
    }
    attio = _FakeLawAttio(account_people=account_people, account_enrollments=account_enrollments)
    screener = Screener(attio, running_campaign_ids=set(), today=date(2026, 9, 14))

    verdict = screener.screen(person, company)
    check("an unclassified candidate at an account with an unclassified "
          "active person is NOT eligible", verdict.eligible, False)
    check("it lands on screen:slice_active — two unknowns are treated as "
          "a collision, not as 'obviously distinct'",
          "screen:slice_active" in verdict.codes, True)

    # Control: the SAME unclassified account, but this candidate's own
    # slice IS known — `elif not candidate` must not fire just because some
    # active person elsewhere happens to be unclassified.
    company2 = _company("co-unclassified-2")
    account_people2 = {
        "co-unclassified-2": [_finder_account_person("existing-unclassified-2", slice_=None)],
    }
    account_enrollments2 = {
        "co-unclassified-2": [_finder_account_enrollment(
            "enr-unclassified-2", "existing-unclassified-2", last_contacted="2026-09-13")],
    }
    attio2 = _FakeLawAttio(account_people=account_people2, account_enrollments=account_enrollments2)
    screener2 = Screener(attio2, running_campaign_ids=set(), today=date(2026, 9, 14))
    known_row = _law_row(9002, slice="Leasing/L2/sales")
    verdict2 = screener2.screen(None, company2, known_row)
    check("a candidate with a KNOWN slice is unaffected by an unclassified "
          "active person elsewhere at the account", verdict2.eligible, True)


def test_preflight_multi_code_precedence() -> None:
    """A lead failing first_name AND hook stops under `preflight:first_name`
    (first in PREFLIGHT_PRECEDENCE) with the hook failure still named in the
    detail — a multi-code lead lands in exactly one bucket, never two, but
    the rest of the story is not silently dropped."""
    from .preflight import Lead, judge_lead
    from .reasons import PREFLIGHT_PRECEDENCE

    person = _person("p-multi-code", "Mitch,", "", "mw@multicode.example", hook=None)
    lead = Lead(person=person, company=None, needs_hook=True, blocked=None)
    failures, _flags = judge_lead(lead, icp=_ICP, in_campaigns=set())
    codes = [c for c, _ in failures]
    check("multi-code lead fails both first_name and hook",
          set(codes), {"first_name", "hook"})

    precedence = {code: i for i, code in enumerate(PREFLIGHT_PRECEDENCE)}
    ordered = sorted(failures, key=lambda f: precedence.get(f[0], 99))
    first, rest = ordered[0], [c for c, _ in ordered[1:]]
    check("multi-code lead stops under preflight:first_name (precedence order)",
          first[0], "first_name")
    detail = first[1] + ("; also failed: " + ", ".join(rest) if rest else "")
    check("multi-code detail also names the hook failure", "hook" in detail, True)


def test_greeting_first_name() -> None:
    """Test batch 2026-10-10: C David Barton's email opened "Hi C,". One
    rule, `normalize.greeting_first_name`, for every greeting: a leading
    initial uses the next real word, never the surname; nothing usable
    gives ''."""
    from .normalize import greeting_first_name

    for entry, want in (
            ({"first_name": "C", "last_name": "Barton", "full_name": "C David Barton"}, "David"),
            ({"first_name": "C David", "last_name": "Barton", "full_name": "C David Barton"},
             "David"),
            ({"first_name": "C", "last_name": "", "full_name": "C David Barton"}, "David"),
            ({"first_name": "C David Barton", "last_name": "", "full_name": "C David Barton"},
             "David"),
            ({"first_name": "P.", "last_name": "Bramble", "full_name": "P. David Bramble"},
             "David"),
            ({"first_name": "P David", "last_name": "Bramble", "full_name": "P David Bramble"},
             "David"),
            ({"first_name": "Jim Miller", "last_name": "", "full_name": "Jim Miller"}, "Jim"),
            ({"first_name": "J", "last_name": "", "full_name": "J"}, ""),
            ({"first_name": "J", "last_name": "Smith", "full_name": "J Smith"}, ""),
            ({"first_name": "J Smith", "last_name": "", "full_name": "J Smith"}, ""),
            ({"first_name": "C.", "last_name": "Barton", "full_name": "C. D. Barton"}, ""),
            ({"first_name": "Dana", "last_name": "Whitfield", "full_name": "Dana Whitfield"},
             "Dana"),
            ({"first_name": "Mary Ann", "last_name": "Lee"}, "Mary Ann"),
            ({"first_name": "Jo", "last_name": "Xu"}, "Jo"),
            ({"first_name": "", "last_name": "", "full_name": "Jane Doe"}, "Jane"),
            ({}, ""), (None, "")):
        check(f"greeting_first_name {entry!r}", greeting_first_name(entry), want)


def test_greeting_first_name_at_dispatch() -> None:
    """The lead payload greets by `greeting_first_name` on BOTH channels, and
    a person left with no usable first name is held at pre-flight under
    `preflight:no_first_name`, never pushed."""
    from .dispatch import Dispatcher, lead_payload, segment_key

    def person(rid, first, last, full, email, company):
        p = _person(rid, first, last, email, company=company,
                    linkedin=f"https://www.linkedin.com/in/{rid}")
        p["values"]["name"][0]["full_name"] = full
        return p

    cos = {f"co-gfn-{i}": _company(f"co-gfn-{i}", name=f"Greeting Co {i}") for i in range(1, 6)}
    barton = person("p-barton", "C", "Barton", "C David Barton", "barton@x1.example", "co-gfn-1")
    bramble = person("p-bramble", "P.", "Bramble", "P. David Bramble", "pb@x2.example",
                     "co-gfn-2")
    miller = person("p-miller", "Jim Miller", "", "Jim Miller", "jim@x3.example", "co-gfn-3")
    lone = person("p-lone", "J", "", "J", "j@x4.example", "co-gfn-4")
    dana = person("p-dana", "Dana", "Whitfield", "Dana Whitfield", "dana@x5.example", "co-gfn-5")

    payload = lead_payload(barton, cos["co-gfn-1"])
    check("email payload: C David Barton is greeted David", payload["first_name"], "David")
    li = lead_payload(barton, cos["co-gfn-1"], channel="LinkedIn")
    check("LinkedIn payload: C David Barton is greeted David, built-in and variable",
          (li["first_name"], li["custom_variables"]["first_name"]), ("David", "David"))
    check("P. David Bramble is greeted David",
          lead_payload(bramble, cos["co-gfn-2"])["first_name"], "David")
    check("Jim Miller in first_name is greeted Jim",
          lead_payload(miller, cos["co-gfn-3"])["first_name"], "Jim")
    check("a lone initial leaves no first name", lead_payload(lone, cos["co-gfn-4"])["first_name"], "")
    check("a normal name is unchanged",
          (lead_payload(dana, cos["co-gfn-5"])["first_name"],
           lead_payload(dana, cos["co-gfn-5"])["last_name"]), ("Dana", "Whitfield"))

    class _Capturing(_FakeInstantly):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.leads: list[dict] = []

        def add_lead(self, cid, lead):
            self.leads.append(lead)
            return super().add_lead(cid, lead)

    people = [barton, bramble, miller, lone, dana]
    attio = _FakeAttio(people, cos.values(), [])
    inst = _Capturing({"cid-a": _campaign()}, membership={})
    key = segment_key(barton, cos["co-gfn-1"])[0]
    report = Dispatcher(attio, inst, icp=_ICP).execute({key: ["cid-a"]})
    preflight_stage = next(s for s in report["ledger"] if s["name"] == "preflight")
    check("the lone initial is held preflight:no_first_name, nobody else is held",
          [(r["id"], r["reason"]) for r in preflight_stage["stopped"]],
          [("p-lone", "preflight:no_first_name")])
    check("pushed with the greeting name, the lone initial never pushed",
          sorted((l["email"], l["first_name"]) for l in inst.leads),
          [("barton@x1.example", "David"), ("dana@x5.example", "Dana"),
           ("jim@x3.example", "Jim"), ("pb@x2.example", "David")])
    check("the run balances", report["balanced"], True)


class _UnbalancedDispatcher:
    """Stands in for `dispatch.Dispatcher` in `test_ledger_unbalanced_exits_one`:
    a real `Ledger` with one row arrived and never decided, so the CLI's
    unbalanced-exit path is exercised against the actual ledger machinery,
    not a canned report. Building a whole realistic queue just to leave one
    row hanging would be the expensive way to prove the same thing."""

    def __init__(self, attio, instantly, icp=None):
        self.attio = attio
        self.instantly = instantly

    def execute(self, routing, progress=None, *, label="dispatch",
               write_run_report=True, report_dir=None):
        from .ledger import Ledger, LedgerError
        from .reasons import FLAGS, REASONS

        led = Ledger("ingest", vocabulary=REASONS, flag_vocabulary=FLAGS)
        led.stage("dispatch").arrive("row-left-hanging")      # never passed or stopped
        try:
            led.balance()
            balanced, unbalanced = True, []
        except LedgerError as e:
            balanced, unbalanced = False, [str(e)]
        return {
            "applied": False, "routed": 0, "pushed": 0, "exhausted_use_cases": 0,
            "already_enrolled": 0, "unrouted_people": 0, "unrouted_segments": [],
            "held_missing_variables": 0, "held_preflight": 0, "already_in_instantly": 0,
            "preflight": {"ok": True, "campaigns": {}, "leads": {"failures": []}},
            "failures": [], "by_campaign": {},
            "ledger": led.to_dict(), "balanced": balanced, "unbalanced": unbalanced,
            "ledger_rendered": led.render(), "run_report": None,
        }


# ═══════════════════════════════════════════════════════════════════ WPL2
# LinkedIn, the second channel, in the SAME run — through the LinkedIn
# engine (Unipile + Convex, tools/linkedin/, provider unipile), the only
# LinkedIn provider since HeyReach retired 2026-09-24 (decisions.md
# 2026-09-24 17:26). Channel rules: `context/process/11-linkedin-heyreach.md`;
# decisions.md's 2026-09-16 18:16 entry and its 18:18 amendment.

def test_wpl2_use_case_token_linkedin() -> None:
    """Requirement #5: `use_case_token` reads the SECOND token of a `li/...`
    name (the lane), never the last — `no-note` and `note` are one A/B test
    of one offer, so both variants of a lane must yield the identical use
    case. A non-`li/` name is completely unaffected."""
    from .dispatch import use_case_token

    check("li/podcast note -> podcast", use_case_token("li/podcast/L4/Owner/note"), "podcast")
    check("li/podcast no-note -> podcast (same use case as the note variant)",
          use_case_token("li/podcast/L4/Owner/no-note"), "podcast")
    check("li/mentorship -> mentorship",
          use_case_token("li/mentorship/L4/Owner/no-note"), "mentorship")
    check("a normal email name is unaffected by the li/ branch (last token, "
          "here also mapped through LEGACY_USE_CASE)",
          use_case_token("Podcast/l4/owner/11-250/podcast-invite"), "podcast")
    check("a normal email name with no legacy mapping keeps its own last token",
          use_case_token("Ops/l3/ops-leader/11-250/triage-escalation"), "triage-escalation")
    check("legacy name mapping is unaffected", use_case_token("PM/2026-09/podcast-invite"),
          "podcast")
    check("no slash at all -> None (unaffected)", use_case_token("PM list all in one"), None)
    check("None campaign name -> None", use_case_token(None), None)


def test_wpl2_linkedin_payload_shape() -> None:
    """Requirement #6: the LinkedIn payload carries `profile_url` VERBATIM
    (the `www.` must survive), `channel: 'LinkedIn'`, and exactly the three
    custom variables `first_name`/`company_name`/`outreach_hook` (never
    `sender_first_name`, the seat's own sender variable) — `resolve_required`/
    `missing_required` still judge the payload that is actually pushed."""
    from .dispatch import lead_payload, missing_required, resolve_required

    co = _company("co-li-payload", name="Reach Co")
    p = _person("p-li-payload", "Liam", "Reach", "liam@x.example", company="co-li-payload",
               linkedin="https://www.linkedin.com/in/liam-reach/")
    payload = lead_payload(p, co, channel="LinkedIn")

    check("LinkedIn payload: profile_url is verbatim, www. and trailing slash survive",
          payload["profile_url"], "https://www.linkedin.com/in/liam-reach/")
    check("LinkedIn payload: channel is LinkedIn", payload["channel"], "LinkedIn")
    check("LinkedIn payload: built-ins unchanged",
          (payload["first_name"], payload["last_name"], payload["company_name"]),
          ("Liam", "Reach", "Reach Co"))
    check("LinkedIn payload: exactly the three custom variables",
          sorted(payload["custom_variables"]),
          ["company_name", "first_name", "outreach_hook"])
    check("LinkedIn payload: sender_first_name is never sent",
          "sender_first_name" in payload["custom_variables"], False)
    check("LinkedIn payload: outreach_hook value is the person's own",
          payload["custom_variables"]["outreach_hook"], "saw your talk")
    check("resolve_required still resolves the hook off the reduced payload",
          resolve_required(payload, "outreach_hook"), "saw your talk")
    check("missing_required finds nothing missing for a fully-populated LinkedIn lead",
          missing_required(payload, ["outreach_hook", "first_name", "company_name"]), [])

    # No hook at all: the key is simply absent, never sent blank.
    p_no_hook = _person("p-li-payload-2", "No", "Hook", "nohook@x.example",
                        company="co-li-payload", hook=None,
                        linkedin="https://www.linkedin.com/in/no-hook")
    payload2 = lead_payload(p_no_hook, co, channel="LinkedIn")
    check("LinkedIn payload: no hook -> only the two built-in custom vars",
          sorted(payload2["custom_variables"]), ["company_name", "first_name"])

    # channel="Email" (the default) is untouched: no profile_url, no channel
    # key, and the FULL flatten() set rather than the reduced three.
    email_payload = lead_payload(p, co)
    check("Email payload: no profile_url key at all", "profile_url" in email_payload, False)
    check("Email payload: no channel key at all", "channel" in email_payload, False)
    check("Email payload: the full variable set, not the reduced three",
          len(email_payload["custom_variables"]) > 3, True)


def test_wpl2_routing_reserved_keys_regression() -> None:
    """Requirement #1/#3: `normalize_routing` skips every reserved key, and
    `routing_channels`/`routing_person_channels` both default to `{}`
    (every lookup answers 'Email') when the keys are absent — the regression
    lock for "a routing.json with no channels/person_channel keys behaves
    exactly as today". `LINKEDIN_PROVIDER_KEY` stays reserved (routing files
    written before 2026-09-24 may carry it) and its value is ignored."""
    from .dispatch import (CHANNELS_KEY, LINKEDIN_PROVIDER_KEY, PEOPLE_KEY,
                           PERSON_CHANNEL_KEY, normalize_routing, routing_channels,
                           routing_person_channels)

    plain = {"seg-a / x / y / z / w / v": ["cid-1", "cid-2"]}
    check("no reserved keys at all: routing_channels is {}", routing_channels(plain), {})
    check("no reserved keys at all: routing_person_channels is {}",
          routing_person_channels(plain), {})
    check("no reserved keys at all: normalize_routing untouched",
          normalize_routing(plain), {"seg-a / x / y / z / w / v":
                                     {"campaigns": ["cid-1", "cid-2"], "require": []}})

    full = {
        "seg-a / x / y / z / w / v": ["cid-1", "cid-2"],
        PEOPLE_KEY: ["p-1", "p-2"],
        CHANNELS_KEY: {"cid-1": "Email", "cid-2": "LinkedIn", "cid-bad": "Slack"},
        PERSON_CHANNEL_KEY: {"p-1": "Email", "p-2": "LinkedIn", "p-bad": "Carrier Pigeon"},
        LINKEDIN_PROVIDER_KEY: "some-legacy-value",
    }
    check("every reserved key skipped by normalize_routing",
          normalize_routing(full), {"seg-a / x / y / z / w / v":
                                    {"campaigns": ["cid-1", "cid-2"], "require": []}})
    check("routing_channels reads the map, dropping an invalid value",
          routing_channels(full), {"cid-1": "Email", "cid-2": "LinkedIn"})
    check("routing_person_channels reads the map, dropping an invalid value",
          routing_person_channels(full), {"p-1": "Email", "p-2": "LinkedIn"})
    check("a not-a-dict channels value is {} , not a crash",
          routing_channels({CHANNELS_KEY: ["not", "a", "dict"]}), {})
    check("a not-a-dict person_channel value is {} , not a crash",
          routing_person_channels({PERSON_CHANNEL_KEY: "nope"}), {})


def test_wpl2_mixed_channel_dispatch_one_run() -> None:
    """Requirements #1/#2/#4/#7/#9: ONE routing table naming both an Email
    and a LinkedIn campaign for the SAME segment key (`segment.py`'s key
    carries no channel, so this is the ordinary case, not an edge case)
    pushes the Email person through the email provider and the LinkedIn
    person through the LinkedIn engine provider (`unipile`), in one
    `execute()` call. Proves: each person is only ever offered THEIR OWN
    channel's campaign (requirement #4); the enrollment shape is
    provider/channel-correct for both (requirement #2) — the LinkedIn row
    is `provider='unipile'`, `channel='LinkedIn'`, and carries NO
    provider-id column at all (its campaign_name is its identity,
    context/process/12-linkedin-engine-prd.md §5.3 row 1); the LinkedIn
    push carries the engine order's `engine` block; a LinkedIn person with
    a `linkedin` value is never stopped `dispatch:waiting_for_linkedin` or
    `dispatch:no_channel`; and every ledger stage balances (requirement
    #9)."""
    from datetime import date
    from .dispatch import CHANNELS_KEY, PERSON_CHANNEL_KEY, Dispatcher, segment_key

    co_email = _company("co-wpl2-email")
    co_li = _company("co-wpl2-li")
    p_email = _person("p-wpl2-email", "Erin", "Mail", "erin@wpl2.example", company="co-wpl2-email")
    p_li = _person("p-wpl2-li", "Liam", "Reach", "liam@wpl2.example", company="co-wpl2-li",
                   linkedin="https://www.linkedin.com/in/liam-reach", location=("CA", "US"))
    key_email, _ = segment_key(p_email, co_email)
    key_li, _ = segment_key(p_li, co_li)
    check("fixture: both people share one segment key (no channel in the key)",
          key_li, key_email)
    key = key_email

    email_campaign = _campaign(id="cid-email", name="Podcast/l4/owner/11-250/podcast-invite")
    li_campaign = _li_campaign("cid-li", "li/podcast/L4/Owner/no-note")

    log: list = []
    attio = _FakeAttio([p_email, p_li], [co_email, co_li], [], dry_run=False, log=log)
    email_provider = _FakeInstantly({"cid-email": email_campaign}, membership={},
                                    dry_run=False, log=log)
    li_provider = _FakeUnipile({"cid-li": li_campaign}, membership={}, dry_run=False, log=log)

    routing = {
        key: ["cid-email", "cid-li"],
        CHANNELS_KEY: {"cid-email": "Email", "cid-li": "LinkedIn"},
        PERSON_CHANNEL_KEY: {"p-wpl2-email": "Email", "p-wpl2-li": "LinkedIn"},
    }
    d = Dispatcher(attio, email_provider, icp=_ICP, linkedin_provider=li_provider)
    r = d.execute(routing, write_run_report=False)

    check("mixed channel: balanced", r["balanced"], True)
    check("mixed channel: nothing unbalanced", r["unbalanced"], [])
    check("mixed channel: no push failures", r["failures"], [])
    check("mixed channel: both routed", r["routed"], 2)
    check("mixed channel: both pushed (neither provider dry)", r["pushed"], 2)
    check("mixed channel: the LinkedIn campaign is judged too, on the LinkedIn channel",
          r["preflight"]["campaigns"]["cid-li"]["channel"], "LinkedIn")
    check("mixed channel: the LinkedIn campaign's copy variables are read from its "
          "real {{}} copy",
          (r["preflight"]["campaigns"]["cid-li"]["uses_hook"],
           r["preflight"]["campaigns"]["cid-li"]["copy_required_vars"]),
          (True, ["outreach_hook"]))
    check("mixed channel: a seats block rides in because LinkedIn was in play",
          r["preflight"]["seats"] is not None, True)
    check("mixed channel: no channel conflict on this clean fixture",
          r["campaign_channel_conflicts"], {})

    dispatch_stage = next(s for s in r["stages"] if s["name"] == "dispatch")
    check("mixed channel: neither person stopped dispatch:waiting_for_linkedin "
          "or dispatch:no_channel — both are reachable on their own channel",
          [s for s in dispatch_stage["stopped"]
           if s["reason"] in ("dispatch:waiting_for_linkedin", "dispatch:no_channel")], [])

    check("mixed channel: the email person pushed through the email provider",
          ("add_lead", "erin@wpl2.example") in log, True)
    check("mixed channel: nothing pushed to the email provider for the LinkedIn person",
          any(e == ("add_lead", "liam@wpl2.example") for e in log), False)
    check("mixed channel: the LinkedIn person pushed through the LinkedIn engine, "
          "profile_url verbatim",
          [p["profile_url"] for _, p in li_provider.add_lead_payloads],
          ["https://www.linkedin.com/in/liam-reach"])
    check("mixed channel: the LinkedIn provider never saw the email person",
          len(li_provider.add_lead_payloads), 1)
    li_payload = li_provider.add_lead_payloads[0][1] if li_provider.add_lead_payloads else {}
    engine = li_payload.get("engine") or {}
    check("mixed channel: the LinkedIn push carries the engine order block",
          (engine.get("person_id"), engine.get("seat_id"), engine.get("recipient_timezone"),
           engine.get("recipient_tz_source"), engine.get("recipient_state")),
          ("p-wpl2-li", "seat-1", "America/Los_Angeles", "state", "CA"))
    check("mixed channel: the engine order carries the pre-flight-rendered steps "
          "({{outreach_hook}} filled from the person's own hook)",
          engine.get("steps"),
          [{"step_id": "invite", "text": "connect"},
           {"step_id": "m1", "text": "saw your talk"}])

    email_row = attio.created["p-wpl2-email"]
    li_row = attio.created["p-wpl2-li"]
    check("mixed channel: the email enrollment carries provider=instantly, channel=Email",
          (email_row.get("provider"), email_row.get("channel")), ("instantly", "Email"))
    check("mixed channel: the email enrollment's id lives under instantly_campaign_id",
          email_row.get("instantly_campaign_id"), "cid-email")
    check("mixed channel: the LinkedIn enrollment carries provider=unipile, channel=LinkedIn",
          (li_row.get("provider"), li_row.get("channel")), ("unipile", "LinkedIn"))
    check("mixed channel: the LinkedIn enrollment's identity is its campaign_name",
          li_row.get("campaign_name"), "li/podcast/L4/Owner/no-note")
    check("mixed channel: the LinkedIn enrollment carries NO provider-id column at all",
          sorted(k for k in li_row if k.endswith("_campaign_id")), [])
    check("mixed channel: the LinkedIn enrollment is Active from today",
          (li_row.get("outcome"), li_row.get("enrolled_date")),
          ("Active", date.today().isoformat()))


def test_wpl2_segment_channel_filtering() -> None:
    """Requirement #4, isolated: a segment holding BOTH channels' people,
    where each channel has its OWN dedicated live campaign, assigns each
    person only options for their own channel — a LinkedIn person is never
    handed the email campaign id, or the reverse, even though both ids sit
    in the same segment's routing entry. Piggybacks on the mixed-channel
    fixture above; the assertion is on `by_campaign`, which names exactly
    which campaign id each push actually landed in."""
    from .dispatch import CHANNELS_KEY, PERSON_CHANNEL_KEY, Dispatcher, segment_key

    co_email = _company("co-seg-email")
    co_li = _company("co-seg-li")
    p_email = _person("p-seg-email", "Erin", "Mail", "erin@seg.example", company="co-seg-email")
    p_li = _person("p-seg-li", "Liam", "Reach", "liam@seg.example", company="co-seg-li",
                   linkedin="https://www.linkedin.com/in/liam-seg", location=("NY", "US"))
    key = segment_key(p_email, co_email)[0]
    check("fixture: shared segment key", segment_key(p_li, co_li)[0], key)

    attio = _FakeAttio([p_email, p_li], [co_email, co_li], [], dry_run=False)
    email_provider = _FakeInstantly(
        {"cid-email": _campaign(id="cid-email", name="Podcast/l4/owner/11-250/podcast-invite")},
        membership={}, dry_run=False)
    li_provider = _FakeUnipile({"cid-li": _li_campaign("cid-li", "li/podcast/L4/Owner/note")},
                               membership={}, dry_run=False)
    routing = {
        key: ["cid-email", "cid-li"],
        CHANNELS_KEY: {"cid-email": "Email", "cid-li": "LinkedIn"},
        PERSON_CHANNEL_KEY: {"p-seg-email": "Email", "p-seg-li": "LinkedIn"},
    }
    r = Dispatcher(attio, email_provider, icp=_ICP,
                   linkedin_provider=li_provider).execute(routing, write_run_report=False)

    check("segment filtering: email person routed only to the email campaign",
          r["by_campaign"].get("cid-email", {}).get("routed"), 1)
    check("segment filtering: LinkedIn person routed only to the LinkedIn campaign",
          r["by_campaign"].get("cid-li", {}).get("routed"), 1)
    check("segment filtering: no cross-over — email campaign never shows 2",
          "cid-email" in r["by_campaign"] and r["by_campaign"]["cid-email"]["routed"], 1)


def test_wpl2_linkedin_push_failure_rollback() -> None:
    """Requirement #9/#3: a failed LinkedIn engine push (a definite
    rejection) rolls the enrollment back to 'Never sent' and restores the
    company's prior `sweep_state` — proof that the write-then-push rollback
    pass (`PushFailed`/`pending_rollbacks`) works for the LinkedIn provider
    exactly as it already does for Instantly/Smartlead. The enrollment the
    rollback closes is the unipile-shaped one (no provider-id column), so
    this also proves that write no longer raises before the push."""
    from .dispatch import Dispatcher, PUSH_FAILED_ENROLLMENT_OUTCOME, segment_key

    co = _company("co-li-rollback", sweep_state="Available")
    p = _person("p-li-rollback", "Fay", "Fail", "fay@x.example", company="co-li-rollback",
               linkedin="https://www.linkedin.com/in/fay-fail", location=("TX", "US"))
    key = segment_key(p, co)[0]
    campaign = _li_campaign("cid-li-rb", "li/podcast/L4/Owner/no-note")

    attio = _FakeAttio([p], [co], [], dry_run=False)
    li_provider = _RejectingUnipile(
        {"cid-li-rb": campaign}, membership={}, dry_run=False,
        reject={"https://www.linkedin.com/in/fay-fail"})
    email_provider = _FakeInstantly({}, membership={}, dry_run=False)
    routing = {key: ["cid-li-rb"], "channels": {"cid-li-rb": "LinkedIn"},
              "person_channel": {"p-li-rollback": "LinkedIn"}}
    r = Dispatcher(attio, email_provider, icp=_ICP,
                   linkedin_provider=li_provider).execute(routing, write_run_report=False)

    check("LinkedIn rollback: balanced", r["balanced"], True)
    check("LinkedIn rollback: one push failure", len(r["failures"]), 1)
    check("LinkedIn rollback: the push was actually attempted (the enrollment write "
          "did not raise first)",
          [pl["profile_url"] for _, pl in li_provider.add_lead_payloads],
          ["https://www.linkedin.com/in/fay-fail"])
    check("LinkedIn rollback: the failure is the provider's rejection, not an "
          "enrollment-write error",
          "simulated push rejection" in (r["failures"][0] if r["failures"] else ""), True)
    check("LinkedIn rollback: one enrollment closed", r["rollbacks"]["enrollments_closed"], 1)
    check("LinkedIn rollback: the company's sweep_state was restored",
          r["rollbacks"]["accounts_restored"], 1)
    check("LinkedIn rollback: the enrollment was actually written before the push "
          "(load-bearing order), unipile-shaped, then closed as Never sent",
          ((attio.created.get("p-li-rollback") or {}).get("provider"),
           [v for (o, rid, v) in attio.merges if o == "campaign_enrollments"]),
          ("unipile", [{"outcome": PUSH_FAILED_ENROLLMENT_OUTCOME}]))
    check("LinkedIn rollback: the company's sweep_state merge restored 'Available'",
          [(o, rid, v) for (o, rid, v) in attio.merges if o == "companies"],
          [("companies", "co-li-rollback", {"sweep_state": "Available"})])


def test_wpl2_preflight_codes_reachable() -> None:
    """The four WPL2 preflight codes (`preflight:no_seat`, `preflight:
    sequence_missing`, `preflight:no_profile_url`, `preflight:
    do_not_contact`) each reachable through `preflight.judge_lead`/
    `judge_campaign` directly — the dedicated fixture
    `test_ledger_dispatch_stations` excludes them from its own shared,
    all-Email path (fixture weight; see the comment there)."""
    from .preflight import Gates, Lead, judge_campaign, judge_lead
    from datetime import date

    co = _company("co-wpl2-codes")

    # no_seat: senders present but nobody healthy.
    from .provider import Account
    no_seat_campaign = _li_campaign("cid-no-seat", "li/sales/L3/Ops/no-note", senders=("dead",))
    jc = judge_campaign("cid-no-seat", no_seat_campaign, {"dead": Account(email="dead", healthy=False)},
                        channel="LinkedIn")
    check("no_seat is a blocking_code, never a failure", jc["blocking_codes"], ["no_seat"])
    check("a blocking_code never flips ok", jc["ok"], True)

    # sequence_missing: a single-step LinkedIn campaign (request only).
    short_campaign = _li_campaign("cid-short", "li/sales/L3/Ops/note", steps=1)
    jc2 = judge_campaign("cid-short", short_campaign, None, channel="LinkedIn")
    check("sequence_missing fires under two steps", jc2["blocking_codes"], ["sequence_missing"])

    icp = _ICP
    p_no_seat = _person("p-no-seat", "No", "Seat", "x@x.example", company="co-wpl2-codes",
                        linkedin="https://www.linkedin.com/in/no-seat")
    lead = Lead(person=p_no_seat, company=co, channel="LinkedIn", campaign_codes=("no_seat",))
    fails, _ = judge_lead(lead, icp=icp, in_campaigns=set())
    check("no_seat lands as a named failure on the lead",
          [c for c, _ in fails if c == "no_seat"], ["no_seat"])

    p_no_url = _person("p-no-url", "No", "Url", "y@x.example", company="co-wpl2-codes")
    lead2 = Lead(person=p_no_url, company=co, channel="LinkedIn")
    fails2, _ = judge_lead(lead2, icp=icp, in_campaigns=set())
    check("preflight:no_profile_url's bare code fires for a LinkedIn lead with no linkedin value",
          [c for c, _ in fails2 if c == "no_profile_url"], ["no_profile_url"])

    p_dnc = _person("p-dnc", "Do", "NotContact", "z@x.example", company="co-wpl2-codes",
                    do_not_contact=True)
    lead3 = Lead(person=p_dnc, company=co, channel="Email")
    fails3, _ = judge_lead(lead3, icp=icp, in_campaigns=set())
    check("do_not_contact fires on the Email channel too (defence in depth)",
          [c for c, _ in fails3 if c == "do_not_contact"], ["do_not_contact"])
    lead4 = Lead(person=p_dnc, company=co, channel="LinkedIn")
    fails4, _ = judge_lead(lead4, icp=icp, in_campaigns=set())
    check("do_not_contact fires on the LinkedIn channel too",
          [c for c, _ in fails4 if c == "do_not_contact"], ["do_not_contact"])


def test_ledger_unbalanced_exits_one() -> None:
    """A row that arrives and is never decided makes the dispatch CLI exit 1
    and print the rendered ledger — cheaper to fake end to end here than
    forcing the same imbalance through a full `run.main` CSV pipeline."""
    import io
    from . import dispatch

    with _env_without("SENDING_PROVIDER"), \
            _json_file({}) as path, \
            _swap(dispatch, Dispatcher=_UnbalancedDispatcher,
                 Attio=_attio_class(_FakeAttio([], [])),
                 Instantly=lambda *a, **k: _FakeInstantly({})), \
            contextlib.redirect_stdout(io.StringIO()), \
            contextlib.redirect_stderr(io.StringIO()) as err:
        code = dispatch.main(["execute", path])
    stderr = err.getvalue()
    check("unbalanced run exits 1", code, 1)
    check("unbalanced run names the stage", "dispatch" in stderr, True)
    check("unbalanced run says UNBALANCED", "UNBALANCED" in stderr, True)
    check("unbalanced run names the hanging row", "row-left-hanging" in stderr, True)


def _run_main_capture(routing, attio, instantly, *, apply=False, dispatcher=None):
    """`_run_main` plus the two things the exit-code rule is judged on: what
    the CLI wrote to stderr, and the run report it PERSISTED (into a tempdir,
    never `tools/ingest/runs/`). Returns `(code, stderr, persisted_or_None)`."""
    import io
    import json as _json
    import tempfile
    from . import dispatch
    from .report import write_report as real_write_report

    written: list[str | None] = []
    swaps = {"Attio": _attio_class(attio), "Instantly": lambda *a, **k: instantly,
             "load_icp": lambda: _ICP}
    if dispatcher is not None:
        swaps["Dispatcher"] = dispatcher
    with tempfile.TemporaryDirectory() as tmp:
        def redirected(**kw):
            kw["directory"] = tmp
            path, built = real_write_report(**kw)
            written.append(path)
            return path, built

        with _env_without("SENDING_PROVIDER"), \
                _json_file(routing) as path, \
                _swap(dispatch, write_report=redirected, **swaps), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            code = dispatch.main(["execute", path] + (["--apply"] if apply else []))
        persisted = None
        if written and written[-1]:
            with open(written[-1]) as f:
                persisted = _json.load(f)
    return code, err.getvalue(), persisted


def test_dispatch_exit_codes() -> None:
    """THE EXIT RULE (2026-09-15). `execute` already routes around a campaign
    that fails pre-flight — its leads stop with `route:campaign_failed_preflight`
    and everyone else is pushed — yet the CLI used to exit 1 whenever any
    campaign problem existed, which hard-stopped the whole day's batch loop
    over a campaign nobody was waiting on. Exit 1 now means only: unbalanced,
    or pre-flight failed AND nothing could be routed at all.

    Three fixtures, one per row of that table, plus the persisted report: the
    failures must survive in `tools/ingest/runs/<date>-<label>.json` so an
    agent can read which campaign broke without re-running a 3-minute sweep.
    """
    from .dispatch import segment_key, verdict

    cos = {"c-1": _company("c-1", name="Company 1"),
           "c-2": _company("c-2", name="Company 2"),
           "c-5": _company("c-5", name="Company 5")}
    good = [_person("p-1", "Dana", "Whitfield", "1@x1.com", company="c-1"),
            _person("p-2", "Eli", "Stone", "2@x2.com", company="c-2")]
    # A different seniority puts Ava in her own segment, so exactly one
    # segment can be aimed at the broken campaign.
    ava = _person("p-9", "Ava", "Long", "ava@f.com", company="c-5", seniority="C-suite")
    key_ok = segment_key(good[0], cos["c-1"])[0]
    key_bad = segment_key(ava, cos["c-5"])[0]

    def ok_campaign(cid="cid-ok"):
        return _campaign(id=cid, name="podcast/L4/Owner/11-250/podcast")

    def dead_campaign(cid="cid-dead", token="triage-escalation"):
        # A genuinely non-sendable campaign — Completed (status 3). This
        # used to be status 0 (Draft), modelled on the real 2026-09-15
        # failure (reconciled, BCC'd, 57 senders, never activated), but
        # Draft no longer fails pre-flight as of 2026-09-15 — it flags
        # `preflight:draft_needs_activation` instead, since the only way to
        # ever activate a Draft clone is to push leads into it first. This
        # fixture is testing "a campaign that fails pre-flight," so it needs
        # a status that actually does.
        return _campaign(id=cid, status=3,
                         name=f"sales/Ops/L2/Manager/11-250/{token}")

    def fakes(campaigns, people):
        return (_FakeAttio(people, cos.values(), dry_run=True),
                _FakeInstantly(campaigns, membership={}, dry_run=True))

    # 1 · One campaign fails, its sibling takes the rest: exit 0.
    attio, inst = fakes({"cid-ok": ok_campaign(), "cid-dead": dead_campaign()},
                        good + [ava])
    code, err, persisted = _run_main_capture(
        {key_ok: ["cid-ok"], key_bad: ["cid-dead"]}, attio, inst)
    check("routed around a failed campaign: exit 0", code, 0)
    check("routed around: stderr says so",
          "PRE-FLIGHT: 1 campaign problem(s) routed around" in err, True)
    check("routed around: stderr names the campaign",
          "sales/Ops/L2/Manager/11-250/triage-escalation" in err, True)
    check("routed around: stderr does not cry FAILED", "PRE-FLIGHT FAILED" in err, False)
    pf = (persisted or {}).get("report", {}).get("preflight", {})
    check("persisted report carries preflight.campaigns",
          sorted(pf.get("campaigns", {})), ["cid-dead", "cid-ok"])
    check("persisted report carries the failure text",
          pf["campaigns"]["cid-dead"]["failures"],
          ["status is Completed (3); must be Active (1) or Paused (2)"])
    check("persisted report: the good campaign still passed",
          pf["campaigns"]["cid-ok"]["ok"], True)
    check("persisted report: two people routed", persisted["report"]["routed"], 2)
    route = next(s for s in persisted["stages"] if s["name"] == "route")
    check("the failed campaign's segment stopped with its own code",
          [(r["id"], r["reason"]) for r in route["stopped"]],
          [("p-9", "route:campaign_failed_preflight")])

    # 2 · Every routed campaign fails: nobody has anywhere to go, exit 1.
    attio, inst = fakes({"cid-dead": dead_campaign(),
                        "cid-dead2": dead_campaign("cid-dead2", "owner-reporting")},
                        good + [ava])
    code, err, persisted = _run_main_capture(
        {key_ok: ["cid-dead"], key_bad: ["cid-dead2"]}, attio, inst)
    check("every campaign failed: exit 1", code, 1)
    check("every campaign failed: stderr says FAILED",
          "PRE-FLIGHT FAILED: 2 campaign problem(s), 0 lead failure(s)" in err, True)
    check("every campaign failed: both named in the persisted report",
          sorted((persisted or {})["report"]["preflight"]["campaigns"]),
          ["cid-dead", "cid-dead2"])
    check("every campaign failed: queue never read",
          persisted["report"]["preflight"]["leads"].get("skipped"),
          "no campaign passed pre-flight; queue not read")

    # 3 · Unbalanced beats everything: routed around or not, exit 1.
    class _UnbalancedButRouted(_UnbalancedDispatcher):
        def execute(self, routing, progress=None, **kw):
            rep = super().execute(routing, progress=progress, **kw)
            rep["routed"] = 2
            rep["preflight"] = {"ok": False, "leads": {"failures": []}, "campaigns": {
                "cid-draft": {"name": "sales/Ops/L2/Manager/11-250/triage-escalation",
                              "ok": False, "failures": ["status is Draft (0)"]},
                "cid-ok": {"name": "podcast/L4/Owner/11-250/podcast",
                           "ok": True, "failures": []}}}
            return rep

    code, err, _ = _run_main_capture({}, _FakeAttio([], []), _FakeInstantly({}),
                                     dispatcher=_UnbalancedButRouted)
    check("unbalanced with everything else routed: exit 1", code, 1)
    check("unbalanced: still says UNBALANCED", "UNBALANCED" in err, True)
    check("unbalanced: still reports the routed-around campaign",
          "routed around" in err, True)

    # 4 · The rest of the table, straight against the pure rule.
    def rep(**kw):
        base = {"balanced": True, "routed": 0, "pushed": 0,
                "preflight": {"ok": True, "campaigns": {}, "leads": {"failures": []}}}
        base.update(kw)
        return base

    held = [{"record_id": "p-c", "code": "first_name", "reason": "not a first name"}]
    check("lead failures with nothing pushed: exit 1",
          verdict(rep(preflight={"ok": False, "campaigns": {},
                                 "leads": {"failures": held}}))[0], 1)
    check("lead failures with people routed: exit 0",
          verdict(rep(routed=2, preflight={"ok": False, "campaigns": {},
                                           "leads": {"failures": held}}))[0], 0)
    check("lead failures on an apply run that pushed: exit 0",
          verdict(rep(routed=2, pushed=2, preflight={"ok": False, "campaigns": {},
                                                     "leads": {"failures": held}}))[0], 0)
    check("clean run: exit 0", verdict(rep())[0], 0)
    check("nothing routed, nothing failed, still clean: exit 0",
          verdict(rep(preflight={"ok": True, "campaigns": {
              "cid-ok": {"name": "x", "ok": True, "failures": []}},
              "leads": {"failures": []}}))[0], 0)


@contextlib.contextmanager
def _no_real_run_reports():
    """Every `Dispatcher.execute()` call writes a run report by default
    (`write_run_report=True` — correct for the real CLI). Several of the 20
    pre-existing tests call `dispatch.main()` or `preflight.main()` — which
    calls `execute()` too, from a file outside this package's scope — with
    neither `--label` nor a way to opt out, so left alone they'd write real
    files into `tools/ingest/runs/` on every test run. Patching the single
    `write_report` name `dispatch.py` calls (module-global lookup, so this
    reaches callers in `preflight.py` too, since it's the same module object)
    redirects every one of those writes into a tempdir for the run, with no
    change to any of the 20 tests' own code and no change to production
    behaviour."""
    import tempfile

    from . import dispatch
    from .report import write_report as real_write_report

    with tempfile.TemporaryDirectory() as tmp:
        def redirected(**kw):
            kw["directory"] = tmp
            return real_write_report(**kw)

        with _swap(dispatch, write_report=redirected):
            yield


def _run(fn) -> None:
    """Call one test function, and if it raises rather than recording a
    FAILURE the normal way, catch it here and record it as one instead.

    WP6b review finding: a single uncaught exception anywhere in this
    file's own test tuple (previously: whatever `fn()` in a bare loop
    raised) escaped straight out of `main()`, so every suite after it
    NEVER RAN — including the two merged-in suites this exists to cover,
    `ACCOUNT_STATE_TESTS` and `PREFLIGHT_TESTS`, and the events selftest.
    One test's crash is real information (it stays a FAILED line below,
    never swallowed into a false green) but it must not blind the one
    documented entry point (`tools/CLAUDE.md`) to every other station."""
    try:
        fn()
    except Exception as e:  # noqa: BLE001 - deliberately broad, see above
        name = getattr(fn, '__name__', repr(fn))
        FAILURES.append(f"{name} raised {e.__class__.__name__}: {e}")


def main() -> int:
    # Evidence guard: `_no_real_run_reports()` already redirects every
    # `Dispatcher.execute()` report write below (including PREFLIGHT_TESTS'
    # own, merged in here) into a tempdir. This is the belt-and-suspenders
    # check that it actually worked — a future test added inside the block
    # that bypasses the patched `write_report` (an explicit `directory=`
    # pointed at the real path, say) fails loudly here instead of leaking a
    # file next to committed run-report evidence (tools/CLAUDE.md).
    _before_runs = real_runs_snapshot()
    with _no_real_run_reports():
        for fn in (test_linkedin, test_email, test_domain, test_name, test_enrich,
                   test_normalize, test_normalize_not_a_person,
                   test_dispatch_assign, test_variables_and_segments,
                   test_events, test_icp_gate, test_preflight_campaign, test_preflight_leads,
                   test_instantly_client, test_attio_batches, test_dispatch_gate,
                   test_planner_writeback, test_dispatch_lead_cap_integration,
                   test_dispatch_capacity_counts_live_mailboxes_only,
                   test_attio_query_drops_a_record_repeated_across_pages,
                   test_attio_retry_429_then_success,
                   test_attio_retry_after_honoured,
                   test_attio_retries_exhausted_raises_after_eight_attempts,
                   test_attio_400_raises_immediately_no_sleep,
                   test_preload_threshold, test_resolver_live_paths,
                   test_resolver_linkedin_case, test_resolver_company_of,
                   test_writer_names, test_preflight_cli,
                   test_ledger_ingest_stations, test_ledger_dispatch_stations,
                   test_dispatch_batch_allowlist,
                   test_dispatch_required_variables,
                   test_dispatch_required_from_copy,
                   test_dispatch_push_failed_rollback,
                   test_dispatch_push_failed_rollback_mixed_company,
                   test_dispatch_push_failed_rollback_write_fails,
                   test_dispatch_add_lead_refused_rolls_back,
                   test_dispatch_push_removes_every_queue_entry,
                   test_dispatch_push_failed_rollback_dry_run,
                   test_ledger_preflight_email_code,
                   test_screen_running_campaign_second_variant,
                   test_screen_running_campaign_smartlead_variant,
                   test_screen_open_deal_company_variant,
                   test_screen_slice_active_unclassified_pair,
                   test_preflight_multi_code_precedence,
                   test_greeting_first_name,
                   test_greeting_first_name_at_dispatch,
                   test_ledger_unbalanced_exits_one, test_dispatch_exit_codes,
                   test_finder_mapping, test_enrich_slice, test_ledger_finder_stations,
                   # WP15 U1 — provider-neutral enrollment writes and reads.
                   test_enr1_instantly_enrollment_writes_instantly_slug,
                   test_enr2_smartlead_enrollment_writes_smartlead_slug_never_instantly,
                   test_enr3_unipile_enrollment_writes_no_provider_id_column,
                   test_hist3_history_skips_campaign_ids_for_unipile_and_retired_rows,
                   test_hist1_and_hist2_history_reads_only_the_current_providers_column,
                   test_mem1_membership_prefers_campaigns_holding,
                   test_mem2_membership_falls_back_to_leads_by_email,
                   test_cap1_lead_cap_prefers_provider_lead_cap,
                   test_cap2_lead_cap_falls_back_to_analytics_when_no_lead_cap,
                   test_cap3_lead_cap_none_from_provider_means_uncapped_not_analytics_fallback,
                   test_cap4_lead_cap_runtime_error_still_falls_back_to_analytics,
                   test_cap5_lead_cap_normalises_a_legacy_provider_shape,
                   # WPL2 — LinkedIn, the second channel.
                   test_wpl2_use_case_token_linkedin,
                   test_wpl2_linkedin_payload_shape,
                   test_wpl2_routing_reserved_keys_regression,
                   test_wpl2_mixed_channel_dispatch_one_run,
                   test_wpl2_segment_channel_filtering,
                   test_wpl2_linkedin_push_failure_rollback,
                   test_wpl2_preflight_codes_reachable):
            _run(fn)
        # test_ledger.py and test_account_state.py are separate files (no
        # cycle: neither imports this module) but this stays the one entry
        # point per the law in tools/CLAUDE.md, so their tests run here too
        # and their failures merge in. Each suite runs even if an earlier
        # one raised — see `_run`.
        for fn in LEDGER_TESTS:
            _run(fn)
        for fn in ACCOUNT_STATE_TESTS:
            _run(fn)
        # WP6b Unit 2 — preflight's new gate checks (test_preflight.py),
        # same one-entry-point law; PREFLIGHT_TESTS is empty until that
        # unit's file exists (see the import guard above).
        for fn in PREFLIGHT_TESTS:
            _run(fn)
        # WP6b Unit 3 — events.py's own selftest, run in-process the same
        # way rather than via a separate `python3 -m` invocation, so one
        # command still covers the whole package.
        from . import events as _events
        _st = getattr(_events, 'selftest', None)
        if callable(_st):
            try:
                FAILURES.extend(_st())
            except Exception as e:  # noqa: BLE001 - see `_run`
                FAILURES.append(f"events.selftest raised {e.__class__.__name__}: {e}")
    FAILURES.extend(LEDGER_FAILURES)
    FAILURES.extend(ACCOUNT_STATE_FAILURES)
    FAILURES.extend(PREFLIGHT_FAILURES)
    _leaked = sorted(real_runs_snapshot() - _before_runs)
    if _leaked:
        FAILURES.append(
            "a test in this suite wrote to the real tools/ingest/runs/ directory: "
            f"{_leaked}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all ingest tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
