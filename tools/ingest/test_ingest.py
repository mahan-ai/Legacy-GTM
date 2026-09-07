"""
Tests for the ingest pipeline. No network, no dependencies:

    python3 -m tools.ingest.test_ingest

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
    """Event ingress, with a fake Attio so no network is needed."""
    from .events import EventSink, handle_instantly, handle_heyreach, _dig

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

    # HeyReach: Attio has no write API for its native activity timeline, so a
    # LinkedIn touch becomes a linkedin_activities row.
    fake = FakeAttio(person(linkedin="https://www.linkedin.com/in/x"), enrollment())
    r = handle_heyreach(EventSink(fake), {
        "event_type": "message_sent",
        "lead": {"profile_url": "https://www.linkedin.com/in/x"},
        "recent_messages": [{"message": "hello"}], "campaign": {"id": 7}})
    check("outbound writes an activity", fake.created[0][0], "linkedin_activities")
    check("outbound direction", fake.created[0][1]["direction"], "Outbound")
    check("outbound touches last_contacted", "last_contacted" in r["person_values"], True)

    # HeyReach classifies reply sentiment itself — no model needed on our side.
    fake = FakeAttio(person(linkedin="https://www.linkedin.com/in/x"), enrollment())
    r = handle_heyreach(EventSink(fake), {
        "event_type": "lead_auto_tagged_negative",
        "lead": {"profile_url": "https://www.linkedin.com/in/x"}})
    check("auto-tag sets interest", r["enrollment_values"]["interest_status"], "Not interested")

    # THE BUG THIS PREVENTS: subscribing to both reply events writes every
    # first reply TWICE. Their dashboard can re-add the webhook in two clicks,
    # so the guard has to live here, not in remote config.
    fake = FakeAttio(person(linkedin="https://www.linkedin.com/in/x"), enrollment())
    r = handle_heyreach(EventSink(fake), {
        "event_type": "message_reply_received",
        "lead": {"profile_url": "https://www.linkedin.com/in/x"},
        "recent_messages": [{"message": "dupe"}]})
    check("first-reply variant ignored", r["ignored"], "message_reply_received")
    check("ignored event writes nothing", fake.created, [])

    # Registered UPPERCASE with HeyReach, documented lowercase. Both must work
    # or every LinkedIn event silently falls through as unrecognised.
    fake = FakeAttio(person(linkedin="https://www.linkedin.com/in/x"), enrollment())
    r = handle_heyreach(EventSink(fake), {
        "event_type": "MESSAGE_SENT",
        "lead": {"profile_url": "https://www.linkedin.com/in/x"},
        "recent_messages": [{"message": "hi"}]})
    check("uppercase event still handled", "last_contacted" in r["person_values"], True)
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

    fails, flags = qualify(None, good_p, icp)
    check("icp: new company passes flagged", (fails, ["icp: new company, facts pending"]),
          ([], flags))

    no_level = rec(niche=["Property Management"], employee_range="51-250")
    fails, flags = qualify(no_level, rec(), icp)
    check("icp: missing level flags, never blocks", (fails, flags),
          ([], ["icp: target level unknown"]))


def main() -> int:
    for fn in (test_linkedin, test_email, test_domain, test_name, test_enrich,
               test_normalize, test_dispatch_assign, test_variables_and_segments,
               test_events, test_icp_gate):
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
