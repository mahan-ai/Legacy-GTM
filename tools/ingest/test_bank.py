"""
Tests for the people bank (C2, 2026-10-05): the finder's persona CSV banked
by name + domain, the `stamp` station, and `Queue.enqueue`. No network: a
FakeAttio stands in through the same seam test_ingest.py uses (a class whose
constructor returns the fake), and every report goes to a tempdir.

    python3 -m tools.ingest.test_bank
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile

from . import pipeline, report, run
from .attio import Attio, AttioError
from .bank import (AccountRow, AccountsFileError, read_accounts_file,
                   stamp_people_found)
from .ledger import Ledger
from .normalize import (Row, clean_found_via, clean_persona, merge_found_via,
                        normalize)
from .queue import Queue
from .reasons import FLAGS, INGEST_STAGES, REASONS
from .resolve import Resolver
from .sources import FINDER, GENERIC, choose, read_csv
from .write import bench_decision, record_sendable

FAILURES: list[str] = []
HERE = os.path.dirname(os.path.abspath(__file__))
PEOPLE_CSV = os.path.join(HERE, "fixtures", "finder_persona.csv")
ACCOUNTS_CSV = os.path.join(HERE, "fixtures", "finder_persona_accounts.csv")

# Record ids of the fixture CRM. The accounts CSV carries UUID-shaped ids so
# the same file can run against live Attio read-only (a non-UUID id would
# fail Attio's record_id filter instead of reading as absent).
CO_ALPHA = "00000000-0000-4000-8000-0000000000a1"
CO_BRAVO = "00000000-0000-4000-8000-0000000000b2"
CO_CHARLIE = "00000000-0000-4000-8000-0000000000c3"
CO_MISSING = "00000000-0000-4000-8000-0000000000d4"   # in the accounts file, not in Attio
CO_OTHER = "co-other"
TODAY = "2026-10-05"
LI = "https://www.linkedin.com/in/"


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ------------------------------------------------------------------ fixtures

def _company(rid: str, domain: str, name: str) -> dict:
    return {"id": {"record_id": rid},
            "values": {"domains": [{"domain": domain}], "name": [{"value": name}]}}


def _person(rid: str, first: str, last: str, *, company: str | None = None,
            linkedin: str | None = None, email: str | None = None,
            verification: str | None = None, persona: str | None = None,
            found_via: str | None = None, bench: bool | None = None,
            job_title: str | None = None, role_type: str | None = None,
            target_level: str | None = None, do_not_contact: bool | None = None) -> dict:
    values: dict = {"name": [{"first_name": first, "last_name": last,
                              "full_name": f"{first} {last}"}]}
    if company:
        values["company"] = [{"target_object": "companies", "target_record_id": company}]
    if linkedin:
        values["linkedin"] = [{"value": linkedin}]
    if email:
        values["email_addresses"] = [{"email_address": email}]
    if verification:
        values["email_verification"] = [{"option": {"title": verification}}]
    if persona:
        values["persona"] = [{"option": {"title": persona}}]
    if found_via:
        values["found_via"] = [{"value": found_via}]
    if bench is not None:
        values["bench"] = [{"value": bench}]
    if job_title:
        values["job_title"] = [{"value": job_title}]
    if role_type:
        values["role_type"] = [{"option": {"title": role_type}}]
    if target_level:
        values["target_level"] = [{"option": {"title": target_level}}]
    if do_not_contact is not None:
        values["do_not_contact"] = [{"value": do_not_contact}]
    return {"id": {"record_id": rid}, "values": values}


def _crm() -> tuple[list[dict], list[dict]]:
    """The CRM finder_persona.csv is resolved against: one record per bucket
    (fixture rows r0..r12, accounts a0..a5)."""
    companies = [
        _company(CO_ALPHA, "alpha-pm.example.com", "Alpha PM"),
        _company(CO_BRAVO, "bravo-pm.example.com", "Bravo Residential"),
        _company(CO_CHARLIE, "charlie-pm.example.com", "Charlie Living"),
        _company(CO_OTHER, "other-pm.example.com", "Other PM"),
    ]
    people = [
        # r0: matched by LinkedIn; Verified email; persona blank. It holds an
        # email, so its labels stay fill-blank: only persona is written
        _person("p-ann", "Ann", "Lee", company=CO_ALPHA, linkedin=LI + "wpb-ann-lee",
                email="ann@alpha-pm.example.com", verification="Verified",
                found_via="website", role_type="Property Management", target_level="L3",
                job_title="Property Manager"),
        # r3: the one Di Moss at bravo, no stored LinkedIn, Catch-all email
        _person("p-di", "Di", "Moss", company=CO_BRAVO,
                email="di@bravo-pm.example.com", verification="Catch-all"),
        # r4: two Ed Hale at bravo
        _person("p-ed-1", "Ed", "Hale", company=CO_BRAVO, linkedin=LI + "wpb-ed-hale-1"),
        _person("p-ed-2", "Ed", "Hale", company=CO_BRAVO, linkedin=LI + "wpb-ed-hale-2"),
        # r5: the one Flo Grant in Attio, at another company
        _person("p-flo", "Flo", "Grant", company=CO_OTHER, linkedin=LI + "wpb-flo-grant"),
        # r11: already banked; a stored bench False becomes True
        _person("p-ivy", "Ivy", "Moe", company=CO_ALPHA, linkedin=LI + "wpb-ivy-moe",
                persona="Leasing manager", role_type="Leasing", target_level="L2",
                job_title="Leasing Manager", found_via="website", bench=False),
        # r12: do-not-contact with a Verified email
        _person("p-jo", "Jo", "Kent", company=CO_CHARLIE, linkedin=LI + "wpb-jo-kent",
                email="jo@charlie-pm.example.com", verification="Verified",
                do_not_contact=True),
        # not a fixture row: charlie has an emailable person who may be
        # contacted, so it is not Exhausted (account_state rule 5; a
        # do-not-contact person does not count) and r5 reaches its own code
        _person("p-pat", "Pat", "Quinn", company=CO_CHARLIE,
                email="pat@charlie-pm.example.com", verification="Verified"),
    ]
    return people, companies


class FakeAttio:
    """Duck-typed Attio over in-memory records. Honours exactly the filters
    the resolver, screener, writer, queue and stamp send; records every
    write; `dry_run` behaves like the real client's."""

    def __init__(self, people, companies, *, dry_run=True, queued=(),
                 fail_merge_ids=(), fail_by_ids=False, fail_entry_post=False):
        self.dry_run = dry_run
        self.writes_skipped = 0
        self.records = {"people": list(people), "companies": list(companies),
                        "campaign_enrollments": []}
        self.entries = [{"parent_record_id": rid, "id": {"entry_id": f"e-{rid}"}}
                        for rid in queued]
        self.calls: list = []
        self.merges: list = []
        self.creates: list = []
        self.patches: list = []
        self.entry_posts: list = []
        self.entry_queries: list = []
        self.fail_merge_ids = set(fail_merge_ids)
        self.fail_by_ids = fail_by_ids
        self.fail_entry_post = fail_entry_post
        self._n = 0

    # -- reads
    def _match(self, record: dict, flt: dict) -> bool:
        if "$or" in flt:
            return any(self._match(record, f) for f in flt["$or"])
        values = record.get("values") or {}
        for key, want in flt.items():
            if key == "record_id":
                if Attio.record_id(record) != want.get("$eq"):
                    return False
            elif key == "name":
                needle = want["full_name"]["$contains"].lower()
                full = (Attio.value(record, "name") or "").lower()
                if needle not in full:
                    return False
            elif key == "domains":
                if want not in [d.get("domain") for d in values.get("domains") or []]:
                    return False
            elif key == "email_addresses":
                if want not in [e.get("email_address") for e in values.get("email_addresses") or []]:
                    return False
            elif isinstance(want, dict) and "target_record_id" in want:
                links = values.get(key) or []
                if not any(l.get("target_record_id") == want["target_record_id"] for l in links):
                    return False
            else:
                if Attio.value(record, key) != want:
                    return False
        return True

    def query(self, obj, filter=None, limit=500):
        self.calls.append(("query", obj, filter))
        return [r for r in self.records[obj] if not filter or self._match(r, filter)]

    def resolve_by(self, obj, attribute, value):
        found = self.query(obj, {attribute: value}, limit=2)
        return found[0] if found else None

    def by_ids(self, obj, ids):
        self.calls.append(("by_ids", obj, list(ids)))
        if self.fail_by_ids:
            raise AttioError("POST /objects/companies/records/query -> 503: down")
        have = {Attio.record_id(r): r for r in self.records[obj]}
        return {i: have[i] for i in ids if i in have}

    def referencing(self, obj, attribute, ids, target_object="people"):
        self.calls.append(("referencing", obj, list(ids)))
        return [r for r in self.records[obj]
                if any(l.get("target_record_id") in ids
                       for l in (r.get("values") or {}).get(attribute) or [])]

    # -- writes
    def merge(self, obj, record_id, values):
        if not values:
            return None
        if self.dry_run:
            self.writes_skipped += 1
            return None
        if record_id in self.fail_merge_ids:
            raise AttioError(f"PUT /objects/{obj}/records/{record_id} -> 500: boom")
        self.merges.append((obj, record_id, dict(values)))
        return {"data": {}}

    def append_multiselect(self, obj, record_id, values):
        if self.dry_run:
            self.writes_skipped += 1
            return None
        self.patches.append((obj, record_id, dict(values)))
        return {"data": {}}

    def create(self, obj, values):
        if self.dry_run:
            self.writes_skipped += 1
            return None
        self._n += 1
        record = {"id": {"record_id": f"new-{obj}-{self._n}"}, "values": {}}
        self.creates.append((obj, dict(values)))
        return {"data": record}

    def _request(self, method, path, body=None):
        self.calls.append((method, path))
        if method == "GET" and path == "/lists":
            return {"data": [{"api_slug": "campaign_queue", "id": {"list_id": "L"}}]}
        if method == "POST" and path == "/lists/L/entries/query":
            offset, limit = body.get("offset", 0), body["limit"]
            self.entry_queries.append(offset)
            return {"data": self.entries[offset:offset + limit]}
        if method == "POST" and path == "/lists/L/entries":
            if self.dry_run:
                raise AssertionError("a dry run must never POST a queue entry")
            if self.fail_entry_post:
                raise AttioError("POST /lists/L/entries -> 500: list unavailable")
            self.entry_posts.append(body["data"]["parent_record_id"])
            return {"data": {}}
        if method == "GET" and path.startswith("/objects/companies/records/"):
            rid = path.rsplit("/", 1)[-1]
            have = {Attio.record_id(r): r for r in self.records["companies"]}
            return {"data": have.get(rid)}
        raise AssertionError(f"unexpected {method} {path}")


def _attio_class(fake):
    """Same seam as test_ingest._attio_class: the module's `Attio` name
    becomes a class whose constructor returns the fake."""
    class PatchedAttio:
        record_id = staticmethod(Attio.record_id)
        value = staticmethod(Attio.value)
        options = staticmethod(Attio.options)

        def __new__(cls, *a, **k):
            return fake
    return PatchedAttio


@contextlib.contextmanager
def _swap(module, **attrs):
    saved = {k: getattr(module, k) for k in attrs}
    for k, v in attrs.items():
        setattr(module, k, v)
    try:
        yield
    finally:
        for k, v in saved.items():
            setattr(module, k, v)


def _stops(result: dict) -> dict[str, dict[str, str]]:
    """{stage: {row id: reason}} from a run's ledger."""
    return {s["name"]: {x["id"]: x["reason"] for x in s["stopped"]}
            for s in result["ledger"]}


def _passed_ids(led_dict: list[dict], stage: str, all_ids: list[str]) -> set[str]:
    stopped = {x["id"] for s in led_dict if s["name"] == stage for x in s["stopped"]}
    return {i for i in all_ids if i not in stopped}


def _run(fake, tmp, **kw):
    with _swap(pipeline, Attio=_attio_class(fake)):
        return pipeline.run_pipeline(PEOPLE_CSV, source="finder", use_llm=False,
                                     label="bank-test", report_dir=tmp,
                                     accounts_file=ACCOUNTS_CSV, today=TODAY, **kw)


# --------------------------------------------------------------------- tests

def test_helpers() -> None:
    check("clean_persona: exact option", clean_persona("C-suite"), "C-suite")
    check("clean_persona: case/space-insensitive", clean_persona("head of  leasing"),
          "Head of leasing")
    check("clean_persona: case-insensitive", clean_persona("leasing manager"), "Leasing manager")
    check("clean_persona: dash/underscore folded", clean_persona("c_suite"), "C-suite")
    check("clean_persona: a title is not a persona", clean_persona("CEO"), None)
    check("clean_persona: blank", clean_persona(""), None)

    check("clean_found_via: reorders and lowercases", clean_found_via("website,LinkedIn"),
          "linkedin, website")
    check("clean_found_via: de-dupes", clean_found_via("linkedin, linkedin"), "linkedin")
    check("clean_found_via: unknown tokens dropped", clean_found_via("podcast, website"),
          "website")
    check("clean_found_via: nothing known -> None", clean_found_via("podcast"), None)
    check("clean_found_via: None", clean_found_via(None), None)

    check("merge_found_via: union in FOUND_VIA order",
          merge_found_via("website", "linkedin"), "linkedin, website")
    check("merge_found_via: an unknown existing token is kept, after the known ones",
          merge_found_via("website, podcast", "linkedin"), "linkedin, website, podcast")
    check("merge_found_via: unknown tokens keep their order",
          merge_found_via("referral, podcast", None), "referral, podcast")
    check("merge_found_via: new unknown tokens are not adopted",
          merge_found_via(None, "podcast, linkedin"), "linkedin")
    check("merge_found_via: both empty -> None", merge_found_via("", None), None)


def test_mapping_coverage() -> None:
    _, headers = read_csv(PEOPLE_CSV)
    mapping, coverage = choose(headers)
    check("persona csv: FINDER wins", mapping.name, "finder")
    check("persona csv: FINDER 11/18", round(coverage, 2), 0.61)
    check("persona csv: GENERIC 7/13", round(GENERIC.coverage(headers), 2), 0.54)
    _, sample = read_csv(os.path.join(HERE, "fixtures", "finder_sample.csv"))
    check("finder_sample: FINDER 14/18", round(FINDER.coverage(sample), 2), 0.78)
    _, law = read_csv(os.path.join(HERE, "fixtures", "law-fixture.csv"))
    check("law-fixture: GENERIC still 0.62", round(GENERIC.coverage(law), 2), 0.62)
    check("FINDER is a name-identity source", FINDER.name_identity, True)
    check("GENERIC is not", GENERIC.name_identity, False)


def test_normalize_buckets() -> None:
    rows, headers = read_csv(PEOPLE_CSV)
    check("fixture: thirteen rows r0..r12", len(rows), 13)
    mapping, _ = choose(headers)
    kept, dropped = normalize(rows, mapping)
    by_index = {r.source_index: r for r in kept}
    check("dropped rows and reasons (r6, r7, r8, r9)",
          sorted((d.source_index, d.reason, d.detail) for d in dropped),
          [(6, "no_identifiers", "name without a company domain"), (7, "missing_name", ""),
           (8, "in_batch_duplicate", "row 2"), (9, "in_batch_duplicate", "row 2")])
    check("kept rows", sorted(by_index), [0, 1, 2, 3, 4, 5, 10, 11, 12])
    check("every row lands in exactly one bucket",
          sorted(list(by_index) + [d.source_index for d in dropped]), list(range(13)))
    check("r2 carries r9's LinkedIn", by_index[2].linkedin, LI + "wpb-cy-park")
    check("r2 found_via merged from r9", by_index[2].found_via, "linkedin, website")
    check("r3: no email, no LinkedIn, still a person identified by name + domain",
          (by_index[3].is_company_only, by_index[3].name_match), (False, True))
    check("r10: 'CEO' is not a persona option -> None", by_index[10].persona, None)
    check("r0: persona cleaned", by_index[0].persona, "C-suite")
    check("r0: found_via canonical", by_index[0].found_via, "linkedin")

    # The later duplicate carries the LinkedIn the earlier one lacked; two
    # rows of one name with different LinkedIn URLs are two people.
    raw = [
        {"first_name": "Mira", "last_name": "Q", "company_domain": "m.example.com",
         "linkedin": "", "found_via": "website"},
        {"first_name": "MIRA", "last_name": "q", "company_domain": "m.example.com",
         "linkedin": "https://www.linkedin.com/in/mira-q", "found_via": "linkedin"},
        {"first_name": "Mira", "last_name": "Q", "company_domain": "m.example.com",
         "linkedin": "https://www.linkedin.com/in/mira-q", "found_via": "linkedin"},
        {"first_name": "Mira", "last_name": "Q", "company_domain": "m.example.com",
         "linkedin": "https://www.linkedin.com/in/mira-q-2", "found_via": "linkedin"},
    ]
    mapping = FINDER.bind(list(raw[0].keys()))
    kept, dropped = normalize(raw, mapping)
    check("LinkedIn copied onto the earlier row", kept[0].linkedin,
          "https://www.linkedin.com/in/mira-q")
    check("found_via merged onto the earlier row", kept[0].found_via, "linkedin, website")
    check("rows 1 and 2 dropped as duplicates of row 0",
          [(d.source_index, d.reason, d.detail) for d in dropped],
          [(1, "in_batch_duplicate", "row 0"), (2, "in_batch_duplicate", "row 0")])
    check("a different LinkedIn is a second person", [r.source_index for r in kept], [0, 3])

    # An email-bearing finder row (the old `tools.finder run` hand-off) is
    # never folded away: it survives and the bank row folds into it; two
    # rows with different emails are two people.
    raw = [
        {"first_name": "Nia", "last_name": "R", "company_domain": "n.example.com",
         "linkedin": "https://www.linkedin.com/in/nia-r", "email": "", "found_via": "website"},
        {"first_name": "Nia", "last_name": "R", "company_domain": "n.example.com",
         "linkedin": "", "email": "nia@n.example.com", "found_via": "linkedin"},
        {"first_name": "Nia", "last_name": "R", "company_domain": "n.example.com",
         "linkedin": "", "email": "nia.r@n.example.com", "found_via": ""},
    ]
    mapping = FINDER.bind(list(raw[0].keys()))
    kept, dropped = normalize(raw, mapping)
    check("email fold: the email rows are kept, the bank row folds into the first",
          ([(r.source_index, r.email) for r in kept],
           [(d.source_index, d.reason, d.detail) for d in dropped]),
          ([(1, "nia@n.example.com"), (2, "nia.r@n.example.com")],
           [(0, "in_batch_duplicate", "row 1")]))
    check("email fold: the kept row inherits LinkedIn and found_via",
          (kept[0].linkedin, kept[0].found_via),
          ("https://www.linkedin.com/in/nia-r", "linkedin, website"))
    raw = [dict(raw[1]), dict(raw[0], linkedin="")]
    kept, dropped = normalize(raw, FINDER.bind(list(raw[0].keys())))
    check("email fold: a later bank row folds into the earlier email row",
          ([r.email for r in kept], [(d.source_index, d.detail) for d in dropped]),
          (["nia@n.example.com"], [(1, "row 0")]))

    # A GENERIC row with no email and no LinkedIn is still company-only.
    generic = GENERIC.bind(["Full Name", "Company Domain"])
    kept, dropped = normalize([{"Full Name": "Ana B", "Company Domain": "x.example.com"}],
                              generic)
    check("GENERIC: name + domain stays company-only (unchanged)",
          (len(kept), kept[0].is_company_only, kept[0].name_match), (1, True, False))


def test_resolver_name_tier() -> None:
    people, companies = _crm()
    res = Resolver(FakeAttio(people, companies))
    res.company("bravo-pm.example.com")
    hit = res.person(name="Di Moss", company_domain="bravo-pm.example.com", name_match=True)
    check("r3: one person of the name at the company: confident match",
          (hit.matched, hit.matched_by, Attio.record_id(hit.record)),
          (True, "name_company", "p-di"))
    other = res.person(name="Di Moss", company_domain="bravo-pm.example.com",
                       linkedin="https://www.linkedin.com/in/someone-else", name_match=True)
    check("a row LinkedIn against no stored LinkedIn still matches",
          (other.matched, other.matched_by), (True, "name_company"))
    legacy = res.person(name="Di Moss", company_domain="bravo-pm.example.com")
    check("without name_match the tier still goes to review (unchanged)",
          (legacy.needs_review, legacy.matched_by), (True, "name_domain"))
    with_email = res.person(name="Di Moss", company_domain="bravo-pm.example.com",
                            email="d@bravo-pm.example.com", name_match=True)
    check("a row with an email keeps today's behaviour", with_email.needs_review, True)
    two = res.person(name="Ed Hale", company_domain="bravo-pm.example.com", name_match=True)
    check("r4: two at the company: review naming the count",
          (two.needs_review, two.reason),
          (True, "2 people named Ed Hale at bravo-pm.example.com"))
    res.company("charlie-pm.example.com")
    fallback = res.person(name="Flo Grant", company_domain="charlie-pm.example.com",
                          name_match=True)
    check("r5: only at another company: review, exactly as today",
          (fallback.needs_review, Attio.record_id(fallback.record)), (True, "p-flo"))
    check("_person_by_name_domain unchanged: first at-company candidate",
          Attio.record_id(res._person_by_name_domain("Ed Hale", "bravo-pm.example.com")),
          "p-ed-1")
    res.company("alpha-pm.example.com")
    clash = res.person(name="Ann Lee", company_domain="alpha-pm.example.com",
                       linkedin=LI + "someone-else", name_match=True)
    check("a different stored LinkedIn is never a name match", clash.matched_by != "name_company",
          True)

    # Two rows of one name with different LinkedIn URLs are two people
    # (normalize keeps both). The stored record has no LinkedIn, and pass 1
    # resolves both before anything is written: only the first may claim it.
    people, companies = _crm()
    res = Resolver(FakeAttio(people, companies))
    res.company("bravo-pm.example.com")
    first = res.person(name="Di Moss", company_domain="bravo-pm.example.com",
                       linkedin=LI + "di-one", name_match=True)
    again = res.person(name="Di Moss", company_domain="bravo-pm.example.com",
                       linkedin="http://www.linkedin.com/in/di-one", name_match=True)
    second = res.person(name="Di Moss", company_domain="bravo-pm.example.com",
                        linkedin=LI + "di-two", name_match=True)
    bare = res.person(name="Di Moss", company_domain="bravo-pm.example.com", name_match=True)
    check("first claimant matches p-di", (first.matched_by, Attio.record_id(first.record)),
          ("name_company", "p-di"))
    check("the same profile spelled differently still matches", again.matched_by, "name_company")
    check("a second claimant with another LinkedIn goes to review",
          (second.needs_review, second.reason),
          (True, f"p-di already name-matched in this batch to {LI}di-one"))
    check("a claimant with no LinkedIn still matches", bare.matched_by, "name_company")


def test_bench_decision_bank() -> None:
    sendable = _person("p1", "A", "B", email="a@x.example.com", verification="Catch-all")
    risky = _person("p2", "A", "B", email="a@x.example.com", verification="Risky")
    no_email = _person("p3", "A", "B", verification="Verified")
    check("record_sendable: Catch-all with an email", record_sendable(sendable), True)
    check("record_sendable: Risky", record_sendable(risky), False)
    check("record_sendable: verification but no email", record_sendable(no_email), False)
    check("record_sendable: None", record_sendable(None), False)
    row = Row(source_index=0, raw={}, name="A B", company_domain="x.example.com",
              name_match=True, person_record=sendable)
    check("bank row, sendable record: benched, may queue", bench_decision(row), (True, "banked"))
    row.person_record = risky
    check("bank row, unsendable record", bench_decision(row), (True, "no_verified_email"))
    row.person_record, row.review_reason = sendable, "2 people named A B"
    check("bank row under review: no confirmed record", bench_decision(row),
          (True, "no_verified_email"))
    plain = Row(source_index=1, raw={}, name="A B", email="a@x.example.com")
    check("a non-bank row with an email is not benched (unchanged)",
          bench_decision(plain), (False, ""))


def _check_balanced(label: str, result: dict) -> None:
    check(f"{label}: balanced", (result["balanced"], result["unbalanced"]), (True, []))
    for s in result["ledger"]:
        check(f"{label}: {s['name']} arrived = passed + stopped",
              s["arrived"], s["passed"] + len(s["stopped"]))


# Expected terminal bucket per fixture row, from the WP-B fixture list.
# A row's terminal bucket is its first stop (clean drops never reach a
# later stage); PASS means it passed every stage it reached.
EXPECTED_ROWS = {
    "row:0": "PASS",                              # Ann Lee: matched, sendable, queued
    "row:1": "queue:bench_no_verified_email",     # Bo Diaz: created, no email
    "row:2": "queue:bench_no_verified_email",     # Cy Park: created, no email
    "row:3": "PASS",                              # Di Moss: name_company, Catch-all
    "row:4": "write:conflicting_identity",        # Ed Hale: two at bravo
    "row:5": "write:conflicting_identity",        # Flo Grant: only at another company
    "row:6": "clean:no_identifiers",              # Gus Ray: no domain
    "row:7": "clean:missing_name",                # nameless
    "row:8": "clean:in_batch_duplicate",          # Cy Park again
    "row:9": "clean:in_batch_duplicate",          # Cy Park with LinkedIn
    "row:10": "queue:bench_no_verified_email",    # Hal Ito: persona 'CEO' dropped
    "row:11": "queue:bench_no_verified_email",    # Ivy Moe: already banked
    "row:12": "screen:do_not_contact",            # Jo Kent
}


def _terminal(result: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for s in result["ledger"]:
        if s["name"] == "stamp":
            continue
        for x in s["stopped"]:
            out.setdefault(x["id"], x["reason"])
    return {rid: out.get(rid, "PASS") for rid in EXPECTED_ROWS}


def test_pipeline_dry() -> None:
    people, companies = _crm()
    fake = FakeAttio(people, companies, dry_run=True)
    with tempfile.TemporaryDirectory() as tmp:
        result = _run(fake, tmp)
        _check_balanced("dry", result)
        check("dry: report file written", bool(result["run_report"])
              and os.path.exists(result["run_report"]), True)
        with open(result["run_report"]) as f:
            on_disk = json.load(f)
    check("dry: stage order includes stamp last",
          [s["name"] for s in result["ledger"]], list(INGEST_STAGES))
    check("dry: every fixture row in its expected bucket", _terminal(result), EXPECTED_ROWS)
    stops = _stops(result)
    check("clean stops", stops["clean"], {"row:6": "clean:no_identifiers",
                                          "row:7": "clean:missing_name",
                                          "row:8": "clean:in_batch_duplicate",
                                          "row:9": "clean:in_batch_duplicate"})
    check("clean duplicate details name row 2",
          {x["id"]: x["detail"] for s in result["ledger"] if s["name"] == "clean"
           for x in s["stopped"] if x["reason"] == "clean:in_batch_duplicate"},
          {"row:8": "row 2", "row:9": "row 2"})
    flags = {s["name"]: {(x["id"], x["reason"]) for x in s.get("flags", [])}
             for s in result["ledger"]}
    check("match: the two review rows flagged needs_review",
          sorted(i for i, r in flags["match"] if r == "match:needs_review"), ["row:4", "row:5"])
    check("screen: r12 flagged do_not_contact",
          ("row:12", "screen:do_not_contact") in flags["screen"], True)
    check("write stops: only the two review rows",
          stops["write"], {"row:4": "write:conflicting_identity",
                           "row:5": "write:conflicting_identity"})
    check("queue stops", stops["queue"], {
        "row:1": "queue:bench_no_verified_email",
        "row:2": "queue:bench_no_verified_email",
        "row:4": "queue:no_person_record",          # review, never written
        "row:5": "queue:no_person_record",
        "row:10": "queue:bench_no_verified_email",
        "row:11": "queue:bench_no_verified_email",
        "row:12": "screen:do_not_contact",
    })
    queue_stage = next(s for s in result["ledger"] if s["name"] == "queue")
    check("queue: only the two sendable records pass (r0, r3)", queue_stage["passed"], 2)
    check("match: by linkedin / name_company / new",
          {k: result["match"]["by"].get(k) for k in ("linkedin", "name_company")},
          {"linkedin": 3, "name_company": 1})
    check("stamp stops", stops["stamp"], {"acct:3": "stamp:no_record_id",
                                          "acct:4": "stamp:duplicate",
                                          "acct:5": "stamp:no_company"})
    check("stamp duplicate detail names the first row",
          [x["detail"] for s in result["ledger"] if s["name"] == "stamp"
           for x in s["stopped"] if x["id"] == "acct:4"], ["row 0"])
    check("stamp summary (dry: would_stamp, zero-people account included)",
          result["stamp"], {"accounts": 6, "would_stamp": 3, "date": TODAY,
                            "by_reason": {"stamp:no_record_id": 1, "stamp:duplicate": 1,
                                          "stamp:no_company": 1}})
    check("report on disk carries the stamp summary", on_disk["report"]["stamp"],
          result["stamp"])
    check("dry: no entry ever POSTed", fake.entry_posts, [])
    check("dry: nothing written", (fake.merges, fake.creates, fake.patches), ([], [], []))
    check("dry: one by_ids read for the stamp",
          [c for c in fake.calls if c[0] == "by_ids"],
          [("by_ids", "companies", [CO_ALPHA, CO_BRAVO, CO_CHARLIE, CO_MISSING])])


def test_fresh_bank_account_not_exhausted() -> None:
    """I1 (2026-10-05): banked target people without an email ARE supply.
    Bravo has nobody with an email; its persona rows used to read the
    account Exhausted at screen and stop at queue on
    `screen:account_exhausted`. A persona row counts as incoming supply, so
    they now stop on the bench code; they are still written and benched."""
    people, companies = _crm()
    people = [p for p in people if Attio.record_id(p) != "p-di"]
    fake = FakeAttio(people, companies, dry_run=False)
    with tempfile.TemporaryDirectory() as tmp:
        result = _run(fake, tmp, apply=True)
    _check_balanced("fresh bank", result)
    stops = _stops(result)
    check("fresh bank: bravo bank rows stop at queue on the bench code, not Exhausted",
          {r: stops["queue"].get(r) for r in ("row:3", "row:10")},
          {r: "queue:bench_no_verified_email" for r in ("row:3", "row:10")})
    created = [v for obj, v in fake.creates if obj == "people"
               and v["name"][0]["full_name"] in ("Di Moss", "Hal Ito")]
    check("fresh bank: still written, benched", [v.get("bench") for v in created], [True, True])


def test_banked_people_are_account_supply() -> None:
    """I1 at the screen: an account whose only people are banked (persona,
    no email) reads Available for a row that brings no supply of its own;
    the same people with a lookup that failed inside 30 days read
    Exhausted (account_state rule 5)."""
    from datetime import date as _date
    from .screen import Screener

    def bravo_people(checked: str | None) -> list[dict]:
        out = []
        for rid, first in (("p-b1", "Ed"), ("p-b2", "Bea")):
            p = _person(rid, first, "Hale", company=CO_BRAVO, persona="Leasing agent",
                        bench=True)
            if checked:
                p["values"]["contact_checked_at"] = [{"value": checked}]
            out.append(p)
        return out

    bravo = _company(CO_BRAVO, "bravo-pm.example.com", "Bravo Residential")
    bare_row = Row(source_index=0, raw={}, name="New Person")
    for label, checked, want in (
            ("banked, never looked up", None, "Available"),
            ("banked, lookup failed 40 days ago", "2026-08-26", "Available"),
            ("banked, lookup failed 5 days ago", "2026-09-30", "Exhausted")):
        fake = FakeAttio(bravo_people(checked), [bravo], dry_run=True)
        screener = Screener(fake, running_campaign_ids=set(), today=_date(2026, 10, 5))
        view = screener._account_view(bravo, bare_row)
        check(f"screen account view: {label}", view.state, want)


def test_pipeline_apply_writes() -> None:
    """The fake is in write mode; nothing leaves the process."""
    people, companies = _crm()
    fake = FakeAttio(people, companies, dry_run=False)
    with tempfile.TemporaryDirectory() as tmp:
        result = _run(fake, tmp, apply=True)
    _check_balanced("apply", result)
    check("apply: every fixture row in its expected bucket", _terminal(result), EXPECTED_ROWS)
    people_merges = {rid: v for obj, rid, v in fake.merges if obj == "people"}

    ann = people_merges.get("p-ann", {})
    check("r0: email-bearing, so first banking fills persona and keeps the old labels",
          {k: ann.get(k) for k in ("persona", "target_level", "role_type", "job_title")},
          {"persona": "C-suite", "target_level": None, "role_type": None, "job_title": None})
    check("r0: found_via merged with the stored source", ann.get("found_via"),
          "linkedin, website")
    check("r0: bench set on a banked person", ann.get("bench"), True)
    check("r0: existing emails and verification never sent",
          ("email_addresses" in ann, "email_verification" in ann), (False, False))

    di = people_merges.get("p-di", {})
    check("r3: name-matched person banked",
          (di.get("persona"), di.get("found_via"), di.get("bench")),
          ("Head of leasing", "website", True))
    check("r3: Catch-all email untouched", "email_addresses" in di, False)

    ivy = people_merges.get("p-ivy", {})
    check("r11: banked labelling is fill-blank, never overwritten",
          [k for k in ("persona", "role_type", "target_level", "job_title") if k in ivy], [])
    check("r11: found_via merged", ivy.get("found_via"), "linkedin, website")
    check("r11: a stored bench False becomes True", ivy.get("bench"), True)

    check("r12: the do-not-contact person is still written", "p-jo" in people_merges, True)
    check("r12: do_not_contact never cleared", "do_not_contact" in people_merges.get("p-jo", {}),
          False)
    check("an existing name is fill-blank: never PUT, never PATCHed",
          ([rid for rid, v in people_merges.items() if "name" in v],
           [rid for _, rid, v in fake.patches if "name" in v]), ([], []))
    check("review rows never written",
          [rid for rid in ("p-ed-1", "p-ed-2", "p-flo") if rid in people_merges], [])

    created_people = [v for obj, v in fake.creates if obj == "people"]
    by_name = {v["name"][0]["full_name"]: v for v in created_people}
    check("created: the new bank rows only, review rows never",
          sorted(by_name), ["Bo Diaz", "Cy Park", "Hal Ito"])
    check("created exactly once each", len(created_people), 3)
    cy = by_name["Cy Park"]
    check("r2 create carries r9's LinkedIn and merged found_via",
          (cy.get("linkedin"), cy.get("found_via")), (LI + "wpb-cy-park", "linkedin, website"))
    bo = by_name["Bo Diaz"]
    check("create carries persona, found_via, bench, company",
          (bo.get("persona"), bo.get("found_via"), bo.get("bench"),
           bo["company"][0]["target_record_id"]),
          ("Leasing manager", "linkedin", True, CO_ALPHA))
    check("create never carries an email",
          [n for n, v in by_name.items() if "email_addresses" in v], [])
    check("r10: unknown persona never written", "persona" in by_name["Hal Ito"], False)

    check("queue: only the sendable records are POSTed", fake.entry_posts, ["p-ann", "p-di"])
    stamps = [(rid, v) for obj, rid, v in fake.merges
              if obj == "companies" and "people_found_at" in v]
    check("people_found_at and the count written on every stampable account, zero included",
          stamps, [(CO_ALPHA, {"people_found_at": TODAY, "people_found": 4}),
                   (CO_BRAVO, {"people_found_at": TODAY, "people_found": 2}),
                   (CO_CHARLIE, {"people_found_at": TODAY, "people_found": 0})])
    check("apply summary key is stamped", result["stamp"]["stamped"], 3)


def test_first_banking_label_set() -> None:
    """The label set overwrites only on a bank-only record (no email, no
    persona yet); an email-bearing record keeps its labels."""
    from .write import Writer
    raw = {"first_name": "Uma", "last_name": "Vo", "company_domain": "alpha-pm.example.com",
           "job_title": "Head of Leasing", "persona": "Head of leasing", "target_level": "L3",
           "role_type": "Leasing", "found_via": "website"}
    mapping = FINDER.bind(list(raw.keys()))
    old = dict(job_title="Leasing Director (corrected)", role_type="Operations",
               target_level="L2")
    for label, email, want in (
            ("bank-only record: the set overwrites", None,
             {"persona": "Head of leasing", "target_level": "L3", "role_type": "Leasing",
              "job_title": "Head of Leasing"}),
            ("email-bearing record: persona fills, labels kept", "uma@alpha-pm.example.com",
             {"persona": "Head of leasing"})):
        record = _person("p-uma", "Uma", "Vo", company=CO_ALPHA, email=email,
                         verification="Verified" if email else None, **old)
        fake = FakeAttio([record], [], dry_run=False)
        (row,), _ = normalize([raw], mapping)
        row.person_record = record
        Writer(fake, Resolver(fake), "b").write_person(row, None)
        written = {k: v for _, _, values in fake.merges for k, v in values.items()
                   if k in ("persona", "target_level", "role_type", "job_title")}
        check(label, written, want)


def test_limit_with_accounts_file_refused() -> None:
    """--limit N would leave accounts whose people were cut stamped as
    searched: both callers refuse the pair before any Attio work."""
    people, companies = _crm()
    fake = FakeAttio(people, companies)
    with tempfile.TemporaryDirectory() as tmp, _swap(report, RUNS_DIR=tmp), \
            _swap(run, Attio=_attio_class(fake)), contextlib.redirect_stdout(io.StringIO()) as out:
        code = run.main(["run", PEOPLE_CSV, "--source", "finder", "--accounts-file",
                         ACCOUNTS_CSV, "--limit", "3", "--no-llm"])
        wrote = os.path.exists(os.path.join(tmp, "ingest"))
    check("cli: --limit with --accounts-file exits 2", code, 2)
    check("cli: refusal printed", "--limit cannot be combined" in out.getvalue(), True)
    check("cli: no Attio call, no report", (fake.calls, wrote), ([], False))
    with tempfile.TemporaryDirectory() as tmp:
        result = _run(fake, tmp, limit=3)
    check("pipeline: refused", (result["ok"], result["error"]),
          (False, "limit_with_accounts_file"))
    check("pipeline: no Attio call", fake.calls, [])


def test_pipeline_write_failure_holds_the_account() -> None:
    """A person at bravo fails to write: bravo is not stamped."""
    people, companies = _crm()
    fake = FakeAttio(people, companies, dry_run=False)
    original = fake.create

    def failing_create(obj, values):
        if obj == "people" and values["name"][0]["full_name"] == "Hal Ito":
            raise AttioError("POST /objects/people/records -> 400: bad value")
        return original(obj, values)

    fake.create = failing_create
    with tempfile.TemporaryDirectory() as tmp:
        result = _run(fake, tmp, apply=True)
    _check_balanced("write failure", result)
    stops = _stops(result)
    check("the failed person stops write:failed", stops["write"].get("row:10"), "write:failed")
    check("its account stops stamp:people_write_failed", stops["stamp"].get("acct:1"),
          "stamp:people_write_failed")
    check("alpha and charlie still stamped",
          (stops["stamp"].get("acct:0"), stops["stamp"].get("acct:2")), (None, None))


def test_stamp_direct() -> None:
    accounts = [AccountRow(0, CO_ALPHA, "alpha-pm.example.com", 2),
                AccountRow(1, CO_BRAVO, "bravo-pm.example.com", 0)]
    _, companies = _crm()

    led = Ledger("ingest", REASONS, FLAGS)
    fake = FakeAttio([], companies, dry_run=False, fail_merge_ids={CO_BRAVO})
    summary = stamp_people_found(fake, accounts, led, today=TODAY,
                                 failed_domains={"alpha-pm.example.com"})
    stage = led.stage("stamp")
    check("direct: balances", stage.balance(), None)
    check("direct: stops", {s.id: s.reason for s in stage._stopped},
          {"acct:0": "stamp:people_write_failed", "acct:1": "stamp:failed"})
    check("direct: failure detail carries the message",
          "boom" in next(s.detail for s in stage._stopped if s.id == "acct:1"), True)
    check("direct: nothing stamped", fake.merges, [])
    check("direct: summary", summary, {"accounts": 2, "stamped": 0, "date": TODAY,
                                       "by_reason": {"stamp:people_write_failed": 1,
                                                     "stamp:failed": 1}})

    led = Ledger("ingest", REASONS, FLAGS)
    fake = FakeAttio([], companies, dry_run=False, fail_by_ids=True)
    summary = stamp_people_found(fake, accounts, led, today=TODAY)
    stage = led.stage("stamp")
    check("read failure: every row stamp:failed",
          [(s.id, s.reason) for s in stage._stopped],
          [("acct:0", "stamp:failed"), ("acct:1", "stamp:failed")])
    check("read failure: nothing written", fake.merges, [])

    led = Ledger("ingest", REASONS, FLAGS)
    summary = stamp_people_found(FakeAttio([], companies), [], led, today=TODAY)
    check("no accounts: no read, empty stage",
          (summary, led.stage("stamp").balance()),
          ({"accounts": 0, "would_stamp": 0, "date": TODAY, "by_reason": {}}, None))


def test_accounts_file() -> None:
    accounts = read_accounts_file(ACCOUNTS_CSV)
    check("accounts: six rows a0..a5", len(accounts), 6)
    check("accounts: a3 blank record id is None", accounts[3].record_id, None)
    check("accounts: people_found parsed", [a.people_found for a in accounts],
          [4, 2, 0, 1, 4, 0])
    check("accounts: ledger id is the file position", accounts[5].ledger_id, "acct:5")
    with tempfile.TemporaryDirectory() as tmp:
        bad = os.path.join(tmp, "bad.csv")
        with open(bad, "w") as f:
            f.write("company_domain,people_found\nalpha-pm.example.com,1\n")
        try:
            read_accounts_file(bad)
            check("missing record_id raises", "no error", "AccountsFileError")
        except AccountsFileError as e:
            check("missing record_id named", "record_id" in str(e), True)


def test_cli() -> None:
    """run.py, the second caller: same stamp, same report, STOP on a bad file
    before any Attio work."""
    people, companies = _crm()
    fake = FakeAttio(people, companies, dry_run=True)
    with tempfile.TemporaryDirectory() as tmp, _swap(report, RUNS_DIR=tmp), \
            _swap(run, Attio=_attio_class(fake)), contextlib.redirect_stdout(io.StringIO()) as out:
        code = run.main(["run", PEOPLE_CSV, "--source", "finder", "--accounts-file",
                         ACCOUNTS_CSV, "--no-llm", "--label", "bank-cli"])
        files = os.listdir(os.path.join(tmp, "ingest"))
        with open(os.path.join(tmp, "ingest", files[0])) as f:
            on_disk = json.load(f)
    check("cli: exit 0", code, 0)
    check("cli: one report written", len(files), 1)
    check("cli: report balanced", on_disk["balanced"], True)
    check("cli: stamp summary in the report",
          (on_disk["report"]["stamp"]["would_stamp"], on_disk["report"]["stamp"]["accounts"]),
          (3, 6))
    check("cli: prints the 7 STAMP line", "7 STAMP    6 accounts, 3 would stamp" in out.getvalue(),
          True)
    check("cli: dry run never POSTs", fake.entry_posts, [])
    cli_stops = {s["name"]: {x["id"]: x["reason"] for x in s["stopped"]}
                 for s in on_disk["stages"]}
    check("cli: no sendable-less row reaches the queue",
          sorted(i for i, r in cli_stops["queue"].items() if r == "queue:bench_no_verified_email"),
          ["row:1", "row:10", "row:11", "row:2"])

    fake = FakeAttio(people, companies)
    with tempfile.TemporaryDirectory() as tmp, _swap(report, RUNS_DIR=tmp), \
            _swap(run, Attio=_attio_class(fake)), contextlib.redirect_stdout(io.StringIO()) as out:
        bad = os.path.join(tmp, "bad.csv")
        with open(bad, "w") as f:
            f.write("domain\nx.example.com\n")
        code = run.main(["run", PEOPLE_CSV, "--source", "finder", "--accounts-file", bad,
                         "--no-llm"])
    check("cli: a bad accounts file exits 1", code, 1)
    check("cli: STOP printed", "STOP" in out.getvalue(), True)
    check("cli: no Attio call before the stop", fake.calls, [])

    fake = FakeAttio(people, companies)
    with tempfile.TemporaryDirectory() as tmp, _swap(report, RUNS_DIR=tmp), \
            _swap(run, Attio=_attio_class(fake)), contextlib.redirect_stdout(io.StringIO()):
        code = run.main(["run", PEOPLE_CSV, "--source", "finder", "--no-llm", "--label", "x"])
        with open(os.path.join(tmp, "ingest", os.listdir(os.path.join(tmp, "ingest"))[0])) as f:
            on_disk = json.load(f)
    check("cli without the flag: stamp is None, no stamp stage",
          (on_disk["report"]["stamp"], "stamp" in [s["name"] for s in on_disk["stages"]]),
          (None, False))


def test_enqueue() -> None:
    fake = FakeAttio([], [], dry_run=False, queued=["p-in"])
    q = Queue(fake)
    check("enqueue: already present", (q.enqueue("p-in"), q.last_error), ("already_present", None))
    check("enqueue: queued", (q.enqueue("p-new"), q.last_error), ("queued", None))
    check("enqueue: POSTed once", fake.entry_posts, ["p-new"])
    check("enqueue: now present", q.enqueue("p-new"), "already_present")
    check("enqueue: stats", (q.stats.queued, q.stats.already_present), (1, 2))

    fake = FakeAttio([], [], dry_run=False, fail_entry_post=True)
    q = Queue(fake)
    check("enqueue: failed", q.enqueue("p-x"), "failed")
    check("enqueue: last_error set, capped", (bool(q.last_error), len(q.last_error) <= 160),
          (True, True))
    check("enqueue: failure counted", len(q.stats.failures), 1)
    fake.fail_entry_post = False
    check("enqueue: last_error cleared on the next success",
          (q.enqueue("p-x"), q.last_error, q.stats.queued), ("queued", None, 1))

    fake = FakeAttio([], [], dry_run=True)
    q = Queue(fake)
    check("enqueue dry: intent, never a POST", (q.enqueue("p-y"), fake.entry_posts),
          ("queued", []))
    check("enqueue dry: membership was read",
          any(c == ("POST", "/lists/L/entries/query") for c in fake.calls), True)


def test_already_queued_pages() -> None:
    ids = [f"p-{i}" for i in range(501)]
    fake = FakeAttio([], [], dry_run=False, queued=ids)
    q = Queue(fake)
    check("entry 501 is seen as already present", q.enqueue("p-500"), "already_present")
    check("paged at offsets 0 and 500", fake.entry_queries, [0, 500])
    fake = FakeAttio([], [], dry_run=False, queued=[f"p-{i}" for i in range(500)])
    Queue(fake).enqueue("p-999")
    check("an exactly-full page asks once more", fake.entry_queries, [0, 500])


TESTS = (
    test_helpers, test_mapping_coverage, test_normalize_buckets, test_resolver_name_tier,
    test_bench_decision_bank, test_pipeline_dry, test_fresh_bank_account_not_exhausted,
    test_banked_people_are_account_supply,
    test_pipeline_apply_writes, test_first_banking_label_set,
    test_limit_with_accounts_file_refused,
    test_pipeline_write_failure_holds_the_account, test_stamp_direct, test_accounts_file,
    test_cli, test_enqueue, test_already_queued_pages,
)


def main() -> int:
    for t in TESTS:
        try:
            t()
        except Exception as e:  # one crash must not hide the rest
            FAILURES.append(f"{t.__name__} raised {e.__class__.__name__}: {e}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} bank tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
