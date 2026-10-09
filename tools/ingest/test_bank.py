"""
Tests for the people bank (C2, 2026-10-05): the finder's persona CSV banked
by name + domain, the `stamp` station with its identity corrections and the
identity-only run (C10), and `Queue.enqueue`. No network: a
FakeAttio stands in through the same seam test_ingest.py uses (a class whose
constructor returns the fake), and every report goes to a tempdir.

    python3 -m tools.ingest.test_bank
"""
from __future__ import annotations

import contextlib
import csv
import io
from dataclasses import replace
import json
import os
import sys
import tempfile

from . import pipeline, report, run
from .attio import Attio, AttioError
from .bank import (IDENTITY_COLUMNS, AccountRow, AccountsFileError,
                   read_accounts_file, read_identity_file, stamp_people_found,
                   write_identity)
from .ledger import Ledger
from .normalize import (Row, clean_found_via, clean_persona, merge_found_via,
                        normalize)
from .queue import Queue
from .reasons import (FLAGS, IDENTITY_FLAGS, IDENTITY_REASONS, IDENTITY_STAGES,
                      INGEST_STAGES, REASONS)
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
        # r5: the one Flo Grant in Attio, at another company, no stored title
        # (the row says Owner): a namesake, so the row's person is created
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
    # Bug sweep 2026-10-09 #5: the one Flo Grant is at another company with
    # no stored title, the row says Owner. A namesake: the row's person is
    # created instead of parked in a review nobody works.
    fallback = res.person(name="Flo Grant", company_domain="charlie-pm.example.com",
                          name_match=True, title="Owner")
    check("r5: only at another company, title differs: a namesake, created",
          (fallback.matched, fallback.needs_review, fallback.record), (False, False, None))
    untitled = res.person(name="Flo Grant", company_domain="charlie-pm.example.com",
                          name_match=True)
    check("a blank row title counts as different: created",
          (untitled.needs_review, untitled.record), (False, None))
    legacy_flo = res.person(name="Flo Grant", company_domain="charlie-pm.example.com")
    check("without name_match the namesake still goes to review (unchanged)",
          (legacy_flo.needs_review, Attio.record_id(legacy_flo.record)), (True, "p-flo"))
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

    # The same title elsewhere keeps the review: often the same person filed
    # under a duplicate company record. Compared ignoring case and spacing.
    people, companies = _crm()
    for p in people:
        if Attio.record_id(p) == "p-flo":
            p["values"]["job_title"] = [{"value": "Owner"}]
    res = Resolver(FakeAttio(people, companies))
    res.company("charlie-pm.example.com")
    same = res.person(name="Flo Grant", company_domain="charlie-pm.example.com",
                      name_match=True, title="  owner ")
    check("same title at another company: review, exactly as before",
          (same.needs_review, same.record and Attio.record_id(same.record)), (True, "p-flo"))
    other = res.person(name="Flo Grant", company_domain="charlie-pm.example.com",
                       name_match=True, title="Leasing Agent")
    check("another title at another company: created",
          (other.needs_review, other.record), (False, None))

    # A member-id URL (the finder's Short mode) against a stored public slug
    # can't be told apart: compatible, so the one Ann Lee at alpha matches.
    people, companies = _crm()
    res = Resolver(FakeAttio(people, companies))
    res.company("alpha-pm.example.com")
    member = res.person(name="Ann Lee", company_domain="alpha-pm.example.com",
                        linkedin=LI + "ACwAAAjK4lMBann", name_match=True)
    check("member id vs stored public slug: a name match",
          (member.matched_by, member.needs_review, Attio.record_id(member.record)),
          ("name_company", False, "p-ann"))
    stored_member = _person("p-m", "Mo", "Lin", linkedin=LI + "ACwAAAjK4lMBmo")
    check("two different member ids still never match",
          Resolver._linkedin_compatible(stored_member, LI + "ACoAAB9zzOther"), False)
    check("a public slug against a stored member id, and the same id lowercased: compatible",
          (Resolver._linkedin_compatible(stored_member, LI + "mo-lin"),
           Resolver._linkedin_compatible(stored_member, "https://linkedin.com/in/acwaaajk4lmbmo")),
          (True, True))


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
    "row:5": "queue:bench_no_verified_email",     # Flo Grant: namesake elsewhere, created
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
    check("match: the one review row flagged needs_review",
          sorted(i for i, r in flags["match"] if r == "match:needs_review"), ["row:4"])
    check("screen: r12 flagged do_not_contact",
          ("row:12", "screen:do_not_contact") in flags["screen"], True)
    check("write stops: only the review row",
          stops["write"], {"row:4": "write:conflicting_identity"})
    check("queue stops", stops["queue"], {
        "row:1": "queue:bench_no_verified_email",
        "row:2": "queue:bench_no_verified_email",
        "row:4": "queue:no_person_record",          # review, never written
        "row:5": "queue:bench_no_verified_email",   # created, no email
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
                            "names_fixed": 0, "linkedins_fixed": 0, "binned": 0, "icp_set": 0, "stale": 0,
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
          sorted(by_name), ["Bo Diaz", "Cy Park", "Flo Grant", "Hal Ito"])
    check("created exactly once each", len(created_people), 4)
    check("r5: Flo Grant created at charlie, not merged onto the namesake",
          by_name["Flo Grant"]["company"][0]["target_record_id"], CO_CHARLIE)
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


def test_site_email_banked_unverified() -> None:
    """2026-10-08: a team-page address rides beside the C1 CSV in an R1
    facts file (C1 has no email columns). It is matched by LinkedIn, else
    name + domain, never used as an identity, and banked as
    `email_verification = Unknown` (never Verified) on a record that holds
    no email; a record with an email, a graded record, or an address
    another person owns is left alone. The row stays benched."""
    from . import site_emails
    from .write import Writer
    header = ["first_name", "last_name", "full_name", "job_title", "linkedin", "company_domain",
              "company_name", "persona", "target_level", "role_type", "found_via", "source_list"]
    rows = [
        ["Ann", "Able", "Ann Able", "CEO", "", "alpha-pm.example.com", "Alpha", "C-suite", "L4",
         "Executive / Owner", "website", "finder-persona-2026-10-08"],
        ["Bob", "Burr", "Bob Burr", "Leasing Manager", "https://www.linkedin.com/in/bobburr",
         "alpha-pm.example.com", "Alpha", "Leasing manager", "L2", "Leasing", "linkedin, website",
         "finder-persona-2026-10-08"],
        ["Cy", "Cole", "Cy Cole", "Leasing Agent", "", "alpha-pm.example.com", "Alpha",
         "Leasing agent", "L1", "Leasing", "website", "finder-persona-2026-10-08"],
    ]
    with tempfile.TemporaryDirectory() as tmp:
        people_csv = os.path.join(tmp, "2026-10-08-b1-people.csv")
        with open(people_csv, "w", newline="") as f:
            csv.writer(f).writerows([header] + rows)
        fact = lambda name, email, linkedin="", expires="2026-11-07": {  # noqa: E731
            "scope": "person", "account_id": CO_ALPHA, "domain": "alpha-pm.example.com",
            "full_name": name, "linkedin": linkedin, "name": "site_email", "value": email,
            "source_url": "https://alpha-pm.example.com/team", "found_at": "2026-10-08",
            "expires_at": expires}
        site_emails.write(site_emails.facts_path(people_csv), {"facts": [
            fact("Ann Able", "ann.able@alpha-pm.example.com"),
            fact("Robert Burr", "bob@alpha-pm.example.com", "https://linkedin.com/in/bobburr/"),
            fact("Cy Cole", "cy@alpha-pm.example.com", expires="2026-10-01"),
        ]})
        check("facts file sits beside the people CSV",
              os.path.basename(site_emails.facts_path(people_csv)),
              "2026-10-08-b1-site-email-facts.json")
        raw, headers = read_csv(people_csv)
        kept, _ = normalize(raw, FINDER.bind(headers))
        block = site_emails.attach(kept, people_csv, "2026-10-08")
        check("attach: matched by name + domain and by LinkedIn; the expired fact skipped",
              ({r.name: r.site_email for r in kept}, block["matched"], block["expired"]),
              ({"Ann Able": "ann.able@alpha-pm.example.com",
                "Bob Burr": "bob@alpha-pm.example.com", "Cy Cole": None}, 2, 1))
        check("the site email is never the row's identity email",
              [r.email for r in kept], [None, None, None])

    raw = {"first_name": "Uma", "last_name": "Vo", "company_domain": "alpha-pm.example.com",
           "job_title": "Leasing Manager", "persona": "Leasing manager", "target_level": "L2",
           "role_type": "Leasing", "found_via": "website"}
    mapping = FINDER.bind(list(raw.keys()))
    site = "uma@alpha-pm.example.com"
    owner = _person("p-other", "Una", "Other", company=CO_ALPHA, email=site, verification="Verified")
    cases = (
        ("new person: created with the address, Unknown", None, [], "written",
         {"email_addresses": [site], "email_verification": "Unknown"}),
        ("bank-only record: address + Unknown", _person("p-uma", "Uma", "Vo", company=CO_ALPHA),
         [], "written", {"email_addresses": [site], "email_verification": "Unknown"}),
        ("record already holds an email: untouched",
         _person("p-uma", "Uma", "Vo", company=CO_ALPHA, email="uma.vo@alpha-pm.example.com"),
         [], "record_has_email", {}),
        ("record graded Invalid with no email: untouched",
         _person("p-uma", "Uma", "Vo", company=CO_ALPHA, verification="Invalid"),
         [], "record_graded", {}),
        ("address owned by another person: untouched",
         _person("p-uma", "Uma", "Vo", company=CO_ALPHA), [owner], "owned_by_other", {}),
    )
    for label, record, others, outcome, want in cases:
        fake = FakeAttio(([record] if record else []) + others, [], dry_run=False)
        (row,), _ = normalize([raw], mapping)
        row.site_email = site
        row.person_record = record
        writer = Writer(fake, Resolver(fake), "b")
        writer.write_person(row, None)
        written = [values for _, values in fake.creates] + [v for _, _, v in fake.merges]
        got = {k: v for values in written for k, v in values.items()
               if k in ("email_addresses", "email_verification")}
        check(f"{label}: writes", got, want)
        check(f"{label}: outcome", row.site_email_outcome, outcome)
        check(f"{label}: still benched, never queueable",
              bench_decision(row), (True, "no_verified_email"))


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
                                       "names_fixed": 0, "linkedins_fixed": 0, "binned": 0, "icp_set": 0, "stale": 0,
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
          ({"accounts": 0, "would_stamp": 0, "date": TODAY, "names_fixed": 0,
            "linkedins_fixed": 0, "binned": 0, "icp_set": 0, "stale": 0, "by_reason": {}}, None))


def test_accounts_file() -> None:
    accounts = read_accounts_file(ACCOUNTS_CSV)
    check("accounts: six rows a0..a5", len(accounts), 6)
    check("accounts: a3 blank record id is None", accounts[3].record_id, None)
    check("accounts: people_found parsed", [a.people_found for a in accounts],
          [4, 2, 0, 1, 4, 0])
    check("accounts: ledger id is the file position", accounts[5].ledger_id, "acct:5")
    check("accounts: an old-format file reads with no identity corrections",
          {(a.attio_name, a.site_name, a.name_action, a.attio_linkedin, a.linkedin,
            a.linkedin_action) for a in accounts}, {(None,) * 6})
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
          ["row:1", "row:10", "row:11", "row:2", "row:5"])
    # Bug sweep 2026-10-09 #33: the CLI passes the row to the screen exactly
    # like run_pipeline, so a row that carries its target level is never
    # flagged level-unknown and the screen flags match the pipeline's.
    cli_flags = sorted((x["id"], x["reason"]) for s in on_disk["stages"] if s["name"] == "screen"
                       for x in s.get("flags", []))
    check("cli: no gate:target_level_unknown (every fixture row carries a level)",
          [i for i, r in cli_flags if r == "gate:target_level_unknown"], [])
    with tempfile.TemporaryDirectory() as tmp:
        piped = _run(FakeAttio(people, companies, dry_run=True), tmp)
    check("cli: screen flags are the pipeline's",
          cli_flags, sorted((x["id"], x["reason"]) for s in piped["ledger"]
                            if s["name"] == "screen" for x in s.get("flags", [])))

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


# ------------------------------------------------- identity corrections (C10)

# The finder's identity CSV columns (C9), in order.
IDENTITY_CSV_COLUMNS = ("record_id", "company_domain", "attio_name", "site_name",
                        "name_source", "name_action", "attio_linkedin", "linkedin",
                        "linkedin_source", "linkedin_action", "detail")
CO_IRT = "00000000-0000-4000-8000-0000000000e5"
CO_ROBBINS = "00000000-0000-4000-8000-0000000000f6"
CO_ARTISAN = "00000000-0000-4000-8000-0000000000a7"
CO_CCL = "00000000-0000-4000-8000-0000000000b8"
LI_CO = "https://www.linkedin.com/company/"


def _identity_crm() -> list[dict]:
    """One company per identity case, shaped after the proof run's accounts."""
    companies = [
        _company(CO_IRT, "irtliving.com", "Highland Ridge Apartments"),
        _company(CO_ROBBINS, "robbinspropertyllc.com", "Robbins Property Associates LLC"),
        _company(CO_ARTISAN, "artisanproperties.com", "Artisan Properties"),
        _company(CO_CCL, "cclmanagement.com", "CCL Management"),
    ]
    companies[2]["values"]["linkedin"] = [{"value": LI_CO + "atesian-properties"}]
    companies[3]["values"]["linkedin"] = [{"value": LI_CO + "cci-management"}]
    return companies


def _identity_rows() -> list[dict]:
    """i0 name write, i1 keep, i2 linkedin write, i3 unverified with a
    linkedin write Attio already holds (other case and a trailing slash),
    i4 i0's company again from a second domain with another site name (the
    duplicate), i5 no record id, i6 not in Attio."""
    def row(rid, domain, attio, site, action, li_action="keep", li="", attio_li=""):
        return {"record_id": rid, "company_domain": domain, "attio_name": attio,
                "site_name": site, "name_source": "og_site_name" if site else "",
                "name_action": action, "attio_linkedin": attio_li, "linkedin": li or attio_li,
                "linkedin_source": "exa" if li_action == "write" else "attio",
                "linkedin_action": li_action, "detail": ""}
    return [
        row(CO_IRT, "irtliving.com", "Highland Ridge Apartments", "IRT Living", "write"),
        row(CO_ROBBINS, "robbinspropertyllc.com", "Robbins Property Associates LLC",
            "Robbins Property", "keep"),
        row(CO_ARTISAN, "artisanproperties.com", "Artisan Properties", "Artisan Properties",
            "keep", "write", "https://linkedin.com/company/artisan-properties",
            LI_CO + "atesian-properties"),
        row(CO_CCL, "cclmanagement.com", "CCL Management", "Beaufort Rentals", "unverified",
            "write", "HTTPS://WWW.LinkedIn.com/company/CCI-Management/",
            LI_CO + "cci-management"),
        row(CO_IRT, "highlandridgeliving.com", "Highland Ridge Apartments",
            "Highland Ridge Living", "write"),
        row("", "noid.example.com", "No Id", "No Id Co", "write"),
        row(CO_MISSING, "missing-pm.example.com", "Gone", "Gone Co", "write"),
    ]


def _write_csv(path: str, columns, rows: list[dict]) -> str:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(columns))
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in columns})
    return path


def test_identity_file() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = _write_csv(os.path.join(tmp, "identity.csv"), IDENTITY_CSV_COLUMNS,
                          _identity_rows())
        rows = read_identity_file(path)
        check("identity file: seven rows", len(rows), 7)
        check("identity file: i0 read", (rows[0].record_id, rows[0].site_name,
                                         rows[0].name_action, rows[0].people_found),
              (CO_IRT, "IRT Living", "write", None))
        check("identity file: blank cells read as None",
              (rows[1].attio_linkedin, rows[5].record_id), (None, None))
        # A new-format accounts.csv (C9): people_found first, then the
        # identity columns; read_accounts_file reads them all.
        acct_cols = ("record_id", "company_domain", "people_found") + IDENTITY_COLUMNS
        acct_rows = [dict(r, people_found=str(i)) for i, r in enumerate(_identity_rows())]
        apath = _write_csv(os.path.join(tmp, "accounts.csv"), acct_cols, acct_rows)
        accts = read_accounts_file(apath)
        check("new-format accounts: identity columns read",
              (accts[0].people_found, accts[0].site_name, accts[0].name_action,
               accts[2].linkedin_action, accts[2].linkedin),
              (0, "IRT Living", "write", "write",
               "https://linkedin.com/company/artisan-properties"))
        # The identity command searched nobody: its CSV handed to the stamp
        # would mark every account in it searched (review finding, 2026-10-05).
        try:
            read_accounts_file(path)
            check("an identity CSV as an accounts file raises", "no error",
                  "AccountsFileError")
        except AccountsFileError as e:
            check("an identity CSV as an accounts file: refused, its columns named",
                  ("identity CSV" in str(e), "name_source" in str(e)), (True, True))
        try:
            read_identity_file(ACCOUNTS_CSV)
            check("old accounts file as an identity file raises", "no error",
                  "AccountsFileError")
        except AccountsFileError as e:
            check("old accounts file: the missing identity columns are named",
                  "name_action" in str(e) and "linkedin_action" in str(e), True)


def _identity_accounts(tmp: str) -> list[AccountRow]:
    acct_cols = ("record_id", "company_domain", "people_found") + IDENTITY_COLUMNS
    # i4 repeats i0's record id (test_identity_duplicate covers it), so the
    # stamp file uses i0..i3 plus i6.
    rows = [dict(r, people_found="2")
            for i, r in enumerate(_identity_rows()) if i in (0, 1, 2, 3, 6)]
    return read_accounts_file(_write_csv(os.path.join(tmp, "a.csv"), acct_cols, rows))


def test_stamp_identity() -> None:
    """The stamp writes the corrections in the same PUT as people_found_at;
    keep / unverified write nothing beyond the stamp."""
    with tempfile.TemporaryDirectory() as tmp:
        accounts = _identity_accounts(tmp)
    led = Ledger("ingest", REASONS, FLAGS)
    fake = FakeAttio([], _identity_crm(), dry_run=False)
    summary = stamp_people_found(fake, accounts, led, today=TODAY)
    stage = led.stage("stamp")
    check("stamp identity: balances", stage.balance(), None)
    check("stamp identity: one PUT per account, corrections inside it",
          [(rid, v) for _, rid, v in fake.merges],
          [(CO_IRT, {"people_found_at": TODAY, "people_found": 2, "name": "IRT Living"}),
           (CO_ROBBINS, {"people_found_at": TODAY, "people_found": 2}),
           (CO_ARTISAN, {"people_found_at": TODAY, "people_found": 2,
                         "linkedin": LI_CO + "artisan-properties"}),
           (CO_CCL, {"people_found_at": TODAY, "people_found": 2, "icp_status": "Unreachable"})])
    check("stamp identity: flags carry old -> new",
          [(f.id, f.reason, f.detail) for f in stage._flags],
          [("acct:0", "stamp:name_fixed",
            f"{CO_IRT} Highland Ridge Apartments -> IRT Living"),
           ("acct:2", "stamp:linkedin_fixed",
            f"{CO_ARTISAN} {LI_CO}atesian-properties -> {LI_CO}artisan-properties"),
           ("acct:3", "stamp:binned", f"{CO_CCL} icp_status - -> Unreachable")])
    check("stamp identity: summary", summary,
          {"accounts": 5, "stamped": 4, "date": TODAY, "names_fixed": 1,
           "linkedins_fixed": 1, "binned": 1, "icp_set": 0, "stale": 0, "by_reason": {"stamp:no_company": 1}})

    led = Ledger("ingest", REASONS, FLAGS)
    fake = FakeAttio([], _identity_crm(), dry_run=True)
    summary = stamp_people_found(fake, accounts, led, today=TODAY)
    check("stamp identity dry: nothing written, four PUTs suppressed",
          (fake.merges, fake.writes_skipped), ([], 4))
    check("stamp identity dry: the same flags, would_stamp",
          ([f.reason for f in led.stage("stamp")._flags], summary["would_stamp"],
           summary["names_fixed"]),
          (["stamp:name_fixed", "stamp:linkedin_fixed", "stamp:binned"], 4, 1))

    # A failed PUT writes neither the stamp nor the correction, and flags nothing.
    led = Ledger("ingest", REASONS, FLAGS)
    fake = FakeAttio([], _identity_crm(), dry_run=False, fail_merge_ids={CO_IRT})
    summary = stamp_people_found(fake, accounts[:1], led, today=TODAY)
    check("stamp identity: a failed PUT stops stamp:failed with no fix flag",
          ([(s.id, s.reason) for s in led.stage("stamp")._stopped],
           led.stage("stamp")._flags, summary["names_fixed"]),
          ([("acct:0", "stamp:failed")], [], 0))


def test_write_identity() -> None:
    check("identity vocabulary: one stage, stops and flags keyed by it",
          (set(IDENTITY_REASONS), set(IDENTITY_FLAGS)), (set(IDENTITY_STAGES),) * 2)
    with tempfile.TemporaryDirectory() as tmp:
        rows = read_identity_file(_write_csv(os.path.join(tmp, "identity.csv"),
                                             IDENTITY_CSV_COLUMNS, _identity_rows()))
    led = Ledger("ingest", IDENTITY_REASONS, IDENTITY_FLAGS)
    fake = FakeAttio([], _identity_crm(), dry_run=False)
    summary = write_identity(fake, rows, led)
    stage = led.stage("identity")
    check("identity: balances", stage.balance(), None)
    check("identity: writes only the corrections, never the stamp",
          [(rid, v) for _, rid, v in fake.merges],
          [(CO_IRT, {"name": "IRT Living"}),
           (CO_ARTISAN, {"linkedin": LI_CO + "artisan-properties"}),
           (CO_CCL, {"icp_status": "Unreachable"})])   # unverified: binned
    check("identity: stops",
          {s.id: s.reason for s in stage._stopped},
          {"acct:1": "identity:nothing_to_write",   # keep
           "acct:4": "identity:duplicate",          # i0's company again
           "acct:5": "identity:no_record_id",
           "acct:6": "identity:no_company"})
    check("identity: nothing_to_write names the actions",
          next(s.detail for s in stage._stopped if s.id == "acct:1"),
          f"{CO_ROBBINS} name keep, linkedin keep")
    check("identity: flags",
          [(f.id, f.reason) for f in stage._flags],
          [("acct:0", "identity:name_fixed"), ("acct:2", "identity:linkedin_fixed"),
           ("acct:3", "identity:binned")])
    check("identity: summary", summary,
          {"accounts": 7, "written": 3, "names_fixed": 1, "linkedins_fixed": 1, "binned": 1, "icp_set": 0,
           "stale": 0,
           "by_reason": {"identity:nothing_to_write": 1, "identity:duplicate": 1,
                         "identity:no_record_id": 1, "identity:no_company": 1}})

    # Attio already holds the site name: nothing to write.
    crm = _identity_crm()
    crm[0]["values"]["name"] = [{"value": "IRT Living"}]
    led = Ledger("ingest", IDENTITY_REASONS, IDENTITY_FLAGS)
    fake = FakeAttio([], crm, dry_run=False)
    write_identity(fake, rows[:1], led)
    check("identity: a name Attio already holds is not rewritten",
          ([(s.id, s.reason) for s in led.stage("identity")._stopped], fake.merges),
          ([("acct:0", "identity:nothing_to_write")], []))

    led = Ledger("ingest", IDENTITY_REASONS, IDENTITY_FLAGS)
    fake = FakeAttio([], _identity_crm(), dry_run=False, fail_merge_ids={CO_ARTISAN})
    summary = write_identity(fake, rows[:3], led)
    check("identity: a failed write stops identity:failed, carries the message",
          [(s.id, s.reason, "boom" in s.detail) for s in led.stage("identity")._stopped
           if s.reason == "identity:failed"], [("acct:2", "identity:failed", True)])
    check("identity: the failed row is not flagged",
          [f.id for f in led.stage("identity")._flags], ["acct:0"])

    led = Ledger("ingest", IDENTITY_REASONS, IDENTITY_FLAGS)
    fake = FakeAttio([], _identity_crm(), dry_run=False, fail_by_ids=True)
    write_identity(fake, rows, led)
    check("identity: a failed read stops every row identity:failed",
          ({s.reason for s in led.stage("identity")._stopped},
           len(led.stage("identity")._stopped), fake.merges),
          ({"identity:failed"}, 7, []))


def test_identity_icp() -> None:
    """The ICP pre-check's apply path (2026-10-08): the identity CSV's
    icp_verdict becomes icp_status on a blank account only, never over a
    status already set, never for 'unclear', never for an unverified or a
    retry row; a status set after the finder read it blank is held back
    stale. Rows built after the 2026-10-06..08 research verdicts."""
    cols = IDENTITY_CSV_COLUMNS + ("confirmed_by", "attio_icp_status", "icp_verdict",
                                   "icp_evidence")
    ids = [f"00000000-0000-4000-8000-00000000c0{i:02d}" for i in range(9)]
    domains = ["communityassoc.example", "rentalsco.example", "unsure.example",
               "raced.example", "binned.example", "unread.example", "renamed.example",
               "setalready.example", "commercialco.example"]
    crm = [_company(rid, d, f"Firm {i}") for i, (rid, d) in enumerate(zip(ids, domains))]
    crm[3]["values"]["icp_status"] = [{"option": {"title": "In ICP"}}]   # set after the read
    crm[7]["values"]["icp_status"] = [{"option": {"title": "In ICP"}}]   # set before the read

    def row(i, action, verdict, read_status="", site=""):
        return {"record_id": ids[i], "company_domain": domains[i], "attio_name": f"Firm {i}",
                "site_name": site or f"Firm {i}", "name_source": "title", "name_action": action,
                "attio_linkedin": "", "linkedin": "", "linkedin_source": "",
                "linkedin_action": "none", "detail": "", "confirmed_by": "attio_name",
                "attio_icp_status": read_status, "icp_verdict": verdict,
                "icp_evidence": "quoted"}
    rows_in = [row(0, "keep", "out_hoa"), row(1, "keep", "in_icp"), row(2, "keep", "unclear"),
               row(3, "keep", "out_str"), row(4, "unverified", "out_commercial"),
               row(5, "retry", "out_hoa"), row(6, "write", "out_not_pm", site="Renamed Co"),
               row(7, "keep", "out_hoa", read_status="In ICP"), row(8, "keep", "out_commercial")]
    with tempfile.TemporaryDirectory() as tmp:
        rows = read_identity_file(_write_csv(os.path.join(tmp, "identity.csv"), cols, rows_in))
    check("icp: the verdict and the status as read are read",
          (rows[0].icp_verdict, rows[7].attio_icp_status, rows[2].attio_icp_status),
          ("out_hoa", "In ICP", None))
    led = Ledger("ingest", IDENTITY_REASONS, IDENTITY_FLAGS)
    fake = FakeAttio([], crm, dry_run=False)
    summary = write_identity(fake, rows, led)
    stage = led.stage("identity")
    check("icp: balances", stage.balance(), None)
    check("icp: blank accounts get the verdict's option; a name fix rides the same PUT",
          [(rid, v) for _, rid, v in fake.merges],
          [(ids[0], {"icp_status": "Out - HOA"}), (ids[1], {"icp_status": "In ICP"}),
           (ids[4], {"icp_status": "Unreachable"}),
           (ids[6], {"name": "Renamed Co", "icp_status": "Out - Not PM"}),
           (ids[8], {"icp_status": "Out - Commercial"})])
    check("icp: unclear, a status set after the read, retry and a status set before write nothing",
          {s.id: s.reason for s in stage._stopped},
          {"acct:2": "identity:nothing_to_write", "acct:3": "identity:stale",
           "acct:5": "identity:nothing_to_write", "acct:7": "identity:nothing_to_write"})
    check("icp: the raced row says what it held back",
          next(s.detail for s in stage._stopped if s.id == "acct:3"),
          f"{ids[3]} Out - STR not written: Attio now holds 'In ICP', the file read it blank")
    check("icp: flags",
          [(f.id, f.reason, f.detail) for f in stage._flags if f.reason == "identity:icp_set"],
          [("acct:0", "identity:icp_set", f"{ids[0]} icp_status - -> Out - HOA (out_hoa)"),
           ("acct:1", "identity:icp_set", f"{ids[1]} icp_status - -> In ICP (in_icp)"),
           ("acct:6", "identity:icp_set", f"{ids[6]} icp_status - -> Out - Not PM (out_not_pm)"),
           ("acct:8", "identity:icp_set",
            f"{ids[8]} icp_status - -> Out - Commercial (out_commercial)")])
    check("icp: summary counts", (summary["icp_set"], summary["binned"], summary["stale"]),
          (4, 1, 1))

    # The same rows through the stamp (an accounts file never carries a
    # verdict today; if one did, the stamp would write it the same way).
    acct_cols = ("record_id", "company_domain", "people_found") + IDENTITY_COLUMNS
    with tempfile.TemporaryDirectory() as tmp:
        accts = read_accounts_file(_write_csv(os.path.join(tmp, "accounts.csv"), acct_cols,
                                              [dict(r, people_found="0") for r in rows_in[:2]]))
    led = Ledger("ingest", REASONS, FLAGS)
    fake = FakeAttio([], crm, dry_run=False)
    stamp_people_found(fake, accts, led, today=TODAY)
    check("icp: the stamp writes a verdict the same way, flagged stamp:icp_set",
          ([v.get("icp_status") for _, _, v in fake.merges],
           [f.reason for f in led.stage("stamp")._flags]),
          (["Out - HOA", "In ICP"], ["stamp:icp_set", "stamp:icp_set"]))


def test_identity_cli() -> None:
    """`run identity IDENTITY.csv` dry: reads the companies, writes nothing,
    and writes a balanced run report."""
    fake = FakeAttio([], _identity_crm(), dry_run=True)
    with tempfile.TemporaryDirectory() as tmp, _swap(report, RUNS_DIR=tmp), \
            _swap(run, Attio=_attio_class(fake)), contextlib.redirect_stdout(io.StringIO()) as out:
        path = _write_csv(os.path.join(tmp, "identity.csv"), IDENTITY_CSV_COLUMNS,
                          _identity_rows())
        code = run.main(["identity", path, "--label", "identity-cli"])
        files = os.listdir(os.path.join(tmp, "ingest"))
        with open(os.path.join(tmp, "ingest", files[0])) as f:
            on_disk = json.load(f)
    check("identity cli: exit 0", code, 0)
    check("identity cli: one report, labelled",
          (len(files), files[0].endswith("-identity-cli.json")), (1, True))
    check("identity cli: report balanced, not applied", (on_disk["balanced"], on_disk["applied"]),
          (True, False))
    stage = on_disk["stages"][0]
    check("identity cli: one identity stage that balances",
          ([s["name"] for s in on_disk["stages"]],
           stage["arrived"] == stage["passed"] + len(stage["stopped"]), stage["arrived"]),
          (["identity"], True, 7))
    check("identity cli: dry summary", (on_disk["report"]["identity"]["would_write"],
                                        on_disk["report"]["identity"]["names_fixed"]), (3, 1))
    check("identity cli: one read, nothing written",
          ([c[0] for c in fake.calls], fake.merges, fake.writes_skipped),
          (["by_ids"], [], 3))
    check("identity cli: prints the proposed name change",
          "Highland Ridge Apartments -> IRT Living" in out.getvalue(), True)
    check("identity cli: DRY RUN banner", "DRY RUN" in out.getvalue(), True)

    fake = FakeAttio([], _identity_crm())
    with tempfile.TemporaryDirectory() as tmp, _swap(report, RUNS_DIR=tmp), \
            _swap(run, Attio=_attio_class(fake)), contextlib.redirect_stdout(io.StringIO()) as out:
        code = run.main(["identity", ACCOUNTS_CSV])
    check("identity cli: an old accounts file exits 1 before any Attio call",
          (code, "STOP" in out.getvalue(), fake.calls), (1, True, []))

    # `run --accounts-file` with a new-format accounts file: the stamp line
    # names the correction it would write in the same PUT.
    people, companies = _crm()
    fake = FakeAttio(people, companies, dry_run=True)
    with tempfile.TemporaryDirectory() as tmp, _swap(report, RUNS_DIR=tmp), \
            _swap(run, Attio=_attio_class(fake)), contextlib.redirect_stdout(io.StringIO()) as out:
        old_rows, _ = read_csv(ACCOUNTS_CSV)
        rows = [dict(r, attio_name="Alpha PM", site_name="Alpha Property Management",
                     name_action="write")
                if r["company_domain"] == "alpha-pm.example.com" else r for r in old_rows]
        accounts = _write_csv(os.path.join(tmp, "accounts.csv"),
                              ("record_id", "company_domain", "people_found") + IDENTITY_COLUMNS,
                              rows)
        code = run.main(["run", PEOPLE_CSV, "--source", "finder", "--accounts-file", accounts,
                         "--no-llm", "--label", "bank-identity"])
        with open(os.path.join(tmp, "ingest", os.listdir(os.path.join(tmp, "ingest"))[0])) as f:
            on_disk = json.load(f)
    check("run with identity columns: exit 0, balanced", (code, on_disk["balanced"]), (0, True))
    check("run with identity columns: one name fix, alpha only (a0; a4 is its duplicate)",
          [(x["id"], x["reason"]) for st in on_disk["stages"] if st["name"] == "stamp"
           for x in st["flags"]], [("acct:0", "stamp:name_fixed")])
    check("run with identity columns: the stamp line names it",
          ("1 company names" in out.getvalue(),
           "Alpha PM -> Alpha Property Management" in out.getvalue()), (True, True))
    check("run with identity columns: dry, nothing written", fake.merges, [])


def _identity_run(crm: list[dict], rows: list[AccountRow]):
    led = Ledger("ingest", IDENTITY_REASONS, IDENTITY_FLAGS)
    fake = FakeAttio([], crm, dry_run=False)
    summary = write_identity(fake, rows, led)
    return fake, summary, led.stage("identity")


def test_identity_stale() -> None:
    """A correction is written only while Attio still holds what the finder
    read (review finding, 2026-10-05): a name or page someone changed after
    the file was made is never overwritten, by the identity run or the stamp."""
    with tempfile.TemporaryDirectory() as tmp:
        rows = read_identity_file(_write_csv(os.path.join(tmp, "identity.csv"),
                                             IDENTITY_CSV_COLUMNS, _identity_rows()))
        accounts = _identity_accounts(tmp)

    # i0: a human corrected the building name after the finder read it.
    crm = _identity_crm()
    crm[0]["values"]["name"] = [{"value": "IRT Living Communities"}]
    fake, summary, stage = _identity_run(crm, rows[:1])
    check("stale name: the identity run writes nothing", fake.merges, [])
    check("stale name: stops identity:stale, naming what Attio holds and what the file read",
          [(s.id, s.reason, "'IRT Living Communities'" in s.detail,
            "'Highland Ridge Apartments'" in s.detail) for s in stage._stopped],
          [("acct:0", "identity:stale", True, True)])
    check("stale name: counted stale, not fixed", (summary["stale"], summary["names_fixed"]),
          (1, 0))
    led = Ledger("ingest", REASONS, FLAGS)
    fake = FakeAttio([], crm, dry_run=False)
    summary = stamp_people_found(fake, accounts[:1], led, today=TODAY)
    check("stale name: the stamp still stamps, without the name",
          [(rid, v) for _, rid, v in fake.merges],
          [(CO_IRT, {"people_found_at": TODAY, "people_found": 2})])
    check("stale name: the stamp flags it",
          ([(f.id, f.reason) for f in led.stage("stamp")._flags], summary["stale"],
           summary["names_fixed"]), ([("acct:0", "stamp:name_stale")], 1, 0))

    # i2: a human cleared the wrong page, or set another, after the read.
    for label, held in (("cleared", []),
                        ("changed", [{"value": LI_CO + "artisan-properties-llc"}])):
        crm = _identity_crm()
        crm[2]["values"]["linkedin"] = held
        fake, _, stage = _identity_run(crm, rows[2:3])
        check(f"stale linkedin ({label}): the identity run writes nothing",
              (fake.merges, [s.reason for s in stage._stopped]), ([], ["identity:stale"]))
        led = Ledger("ingest", REASONS, FLAGS)
        fake = FakeAttio([], crm, dry_run=False)
        stamp_people_found(fake, accounts[2:3], led, today=TODAY)
        check(f"stale linkedin ({label}): the stamp leaves the page alone, flagged",
              ([v for _, _, v in fake.merges], [f.reason for f in led.stage("stamp")._flags]),
              ([{"people_found_at": TODAY, "people_found": 2}], ["stamp:linkedin_stale"]))

    # One stale correction, one fresh: only the fresh one is written.
    mixed = replace(rows[2], name_action="write", attio_name="Artisan Props",
                    site_name="Artisan Properties Group")
    fake, summary, stage = _identity_run(_identity_crm(), [mixed])
    check("one stale, one fresh: only the fresh correction is written",
          [(rid, v) for _, rid, v in fake.merges],
          [(CO_ARTISAN, {"linkedin": LI_CO + "artisan-properties"})])
    check("one stale, one fresh: passes, flagged both ways",
          (stage._stopped, [f.reason for f in stage._flags], summary["stale"]),
          ([], ["identity:linkedin_fixed", "identity:name_stale"], 1))

    # The guard reads Attio the way the finder did (C8): a name that is only
    # the domain, or blank, was read as no name; spaces around it don't count.
    for label, held, read in (("domain as name", "IRTLiving.com", None),
                              ("blank name", None, None),
                              ("padded name", "  Highland Ridge Apartments ",
                               "Highland Ridge Apartments")):
        crm = _identity_crm()
        crm[0]["values"]["name"] = [{"value": held}] if held else []
        fake, _, _ = _identity_run(crm, [replace(rows[0], attio_name=read)])
        check(f"unchanged name ({label}): written", [v for _, _, v in fake.merges],
              [{"name": "IRT Living"}])

    # LinkedIn compares as a page: the one the file read, spelled another way.
    crm = _identity_crm()
    crm[2]["values"]["linkedin"] = [{"value": "http://linkedin.com/company/Atesian-Properties/"}]
    fake, _, _ = _identity_run(crm, rows[2:3])
    check("unchanged linkedin (other spelling): written", [v for _, _, v in fake.merges],
          [{"linkedin": LI_CO + "artisan-properties"}])
    # A homepage page for a company Attio had none for (linkedin_source 'homepage').
    homepage = replace(rows[2], attio_linkedin=None)
    crm = _identity_crm()
    crm[2]["values"]["linkedin"] = []
    fake, _, _ = _identity_run(crm, [homepage])
    check("homepage page, Attio still has none: written", [v for _, _, v in fake.merges],
          [{"linkedin": LI_CO + "artisan-properties"}])
    fake, _, stage = _identity_run(_identity_crm(), [homepage])
    check("homepage page, Attio got one since: not written",
          (fake.merges, [s.reason for s in stage._stopped]), ([], ["identity:stale"]))


def test_identity_duplicate() -> None:
    """One company on two rows (two domains, two site names): the first row
    wins in the identity run as in the stamp, so the same file writes the
    same name either way (review finding, 2026-10-05)."""
    picked = [r for i, r in enumerate(_identity_rows()) if i in (0, 4)]
    with tempfile.TemporaryDirectory() as tmp:
        rows = read_identity_file(_write_csv(os.path.join(tmp, "identity.csv"),
                                             IDENTITY_CSV_COLUMNS, picked))
        accounts = read_accounts_file(_write_csv(
            os.path.join(tmp, "accounts.csv"),
            ("record_id", "company_domain", "people_found") + IDENTITY_COLUMNS,
            [dict(r, people_found="2") for r in picked]))
    fake, summary, stage = _identity_run(_identity_crm(), rows)
    check("duplicate: one write, the first row's name",
          [(rid, v) for _, rid, v in fake.merges], [(CO_IRT, {"name": "IRT Living"})])
    check("duplicate: the second row stops identity:duplicate, naming the first",
          [(s.id, s.reason, s.detail) for s in stage._stopped],
          [("acct:1", "identity:duplicate", f"{CO_IRT} row 0")])
    check("duplicate: one fix counted, one flag",
          (summary["names_fixed"], [f.detail for f in stage._flags]),
          (1, [f"{CO_IRT} Highland Ridge Apartments -> IRT Living"]))
    led = Ledger("ingest", REASONS, FLAGS)
    fake = FakeAttio([], _identity_crm(), dry_run=False)
    stamp_people_found(fake, accounts, led, today=TODAY)
    check("duplicate: the stamp fed the same rows writes the same name",
          ([v.get("name") for _, _, v in fake.merges],
           [s.reason for s in led.stage("stamp")._stopped]),
          (["IRT Living"], ["stamp:duplicate"]))


def test_identity_csv_refused_as_accounts_file() -> None:
    """`run --accounts-file <the -identity.csv>` would stamp people_found_at
    on accounts the free identity command never searched, and the planner
    would never send them to the finder. Both callers refuse it before any
    Attio work (review finding, 2026-10-05)."""
    people, companies = _crm()
    fake = FakeAttio(people, companies)
    with tempfile.TemporaryDirectory() as tmp, _swap(report, RUNS_DIR=tmp), \
            _swap(run, Attio=_attio_class(fake)), contextlib.redirect_stdout(io.StringIO()) as out:
        path = _write_csv(os.path.join(tmp, "2026-10-05-batch-identity.csv"),
                          IDENTITY_CSV_COLUMNS, _identity_rows())
        code = run.main(["run", PEOPLE_CSV, "--source", "finder", "--accounts-file", path,
                         "--no-llm"])
        wrote = os.path.exists(os.path.join(tmp, "ingest"))
        with _swap(pipeline, Attio=_attio_class(fake)):
            result = pipeline.run_pipeline(PEOPLE_CSV, source="finder", use_llm=False,
                                           label="refused", report_dir=tmp,
                                           accounts_file=path, today=TODAY)
    check("cli: an identity CSV as --accounts-file exits 1, saying why",
          (code, "STOP" in out.getvalue(), "identity CSV" in out.getvalue()), (1, True, True))
    check("cli: no Attio call, no report", (fake.calls, wrote), ([], False))
    check("pipeline: refused as a bad accounts file", (result["ok"], result["error"]),
          (False, "accounts_file"))
    check("pipeline: no Attio call", fake.calls, [])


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


def test_bin_never_overwrites_out() -> None:
    """An unverified identity bins a blank or In ICP account, never one already
    Out (2026-10-08, rh-45.com: Out - Not PM binned to Unreachable)."""
    from .bank import AccountRow, identity_values
    def rec(status):
        values = {"name": [{"value": "Rhodium Management"}]}
        if status:
            values["icp_status"] = [{"option": {"title": status}}]
        return {"id": {"record_id": "co-1"}, "values": values}
    row = AccountRow(0, "co-1", "rh-45.com", None, attio_name="Rhodium Management",
                     name_action="unverified")
    for status, binned in (("Out - Not PM", False), ("Out - Commercial", False),
                           (None, True), ("In ICP", True)):
        values, fixed, _stale = identity_values(row, rec(status))
        check(f"bin over {status or 'blank'}", values.get("icp_status") == "Unreachable", binned)


TESTS = (
    test_bin_never_overwrites_out,
    test_helpers, test_mapping_coverage, test_normalize_buckets, test_resolver_name_tier,
    test_bench_decision_bank, test_pipeline_dry, test_fresh_bank_account_not_exhausted,
    test_banked_people_are_account_supply,
    test_pipeline_apply_writes, test_first_banking_label_set, test_site_email_banked_unverified,
    test_limit_with_accounts_file_refused,
    test_pipeline_write_failure_holds_the_account, test_stamp_direct, test_accounts_file,
    test_cli, test_identity_file, test_stamp_identity, test_write_identity, test_identity_icp,
    test_identity_cli,
    test_identity_stale, test_identity_duplicate, test_identity_csv_refused_as_accounts_file,
    test_enqueue, test_already_queued_pages,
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
