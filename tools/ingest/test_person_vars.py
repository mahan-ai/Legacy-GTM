"""R4 (context/process/16-research-driven-allocation.md; decisions.md
2026-10-05, "Send-time variables live on the person as one `send_vars`
field"): an Email pick's per-pick variables reach the lead's
`custom_variables` from the person's `send_vars` written for its campaign,
never from the routing file, and a pick whose `send_vars` expired by push
time is held `push:fact_expired`. Fixtures only, no network:

    python3 -m tools.ingest.test_person_vars

Imports the shared fakes from test_ingest.py (safe: its tests run only under
its own `__main__` guard), as test_dispatch_cap.py does.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from .dispatch import (PEOPLE_KEY, PERSON_CAMPAIGN_KEY, PERSON_VARS_EXPIRE_KEY, PERSON_VARS_KEY,
                       Dispatcher, cannot_go, fact_expired, lead_payload, missing_required,
                       normalize_routing, parse_expiry, read_send_vars, resolve_required,
                       routing_person_vars, routing_person_vars_expire, segment_key,
                       send_vars_for, sendable, uses_pick_vars)
from .review import render_email, step_one
from .preflight import _as_campaign
from .segment import flatten
from .test_ingest import _ICP, _FakeAttio, _FakeInstantly, _campaign, _company, _person

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


LISTING = {"listing_name": "221 Lime St", "listing_days": "75", "l3_first_name": "Dana"}
SLOW_NAME = "sales/Leasing/L4/C-suite/11-250/slow-listing"
FUTURE = "2999-01-01"
PAST = "2000-01-01T00:00:00Z"


def _camp(cid: str, name: str, subject: str, body: str) -> dict:
    """An Instantly-shaped campaign (what `_FakeInstantly` serves) whose step
    1 carries the given copy; delays 3/5/0, BCC and senders as pre-flight
    wants them."""
    return _campaign(id=cid, name=name, sequences=[{"steps": [
        {"type": "email", "delay": 3, "delay_unit": "days",
         "variants": [{"subject": subject, "body": body}]},
        {"delay": 5, "delay_unit": "days", "variants": [{"subject": "re", "body": "..."}]},
        {"delay": 0, "delay_unit": "days", "variants": [{"subject": "re", "body": "..."}]},
    ]}])


SLOW = _camp("cid-slow", SLOW_NAME,
             "{{listing_name}}", "Hi {{firstName}}, {{listing_name}} has been on the market "
             "{{listing_days}} days. {{l3_first_name}} would know.")


def send_vars(facts: dict | None = None, *, campaign: str = SLOW_NAME,
              expires: str | None = FUTURE) -> dict:
    """A `send_vars` object as `review render` writes it."""
    sv = {**(LISTING if facts is None else facts), "_campaign": campaign}
    if expires is not None:
        sv["_expires_at"] = expires
    return sv


def approve(person: dict, company: dict, sv: dict, campaign: dict = SLOW) -> dict:
    """The person exactly as Luka leaves them after approving: `send_vars`
    and the `review_email` rendered from them (what `review render` writes),
    `hook_status` approved."""
    c = _as_campaign(campaign)
    text, _ = render_email(c.name, step_one(c), lead_payload(person, company, send_vars=sv))
    person["values"]["send_vars"] = [{"value": json.dumps(sv)}]
    person["values"]["review_email"] = [{"value": text}]
    person["values"]["hook_status"] = [{"option": {"title": "approved"}}]
    return person


class _Capturing(_FakeInstantly):
    """`_FakeInstantly` that keeps every payload `add_lead` was handed."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.payloads: dict[str, tuple[str, dict]] = {}

    def add_lead(self, cid, lead):
        self.payloads[lead["email"]] = (cid, lead)
        return super().add_lead(cid, lead)


def _people(n: int, prefix: str = "p", *, sv: dict | None = None) -> tuple[list[dict], list[dict]]:
    """n people, one company each (no account rule ever holds one), no
    hook (the slow-listing copy needs none). With `sv`, each is approved on
    those `send_vars`."""
    people, companies = [], []
    for i in range(n):
        co = _company(f"co-{prefix}{i}", name=f"Co {i}")
        companies.append(co)
        p = _person(f"{prefix}{i}", f"First{i}", f"Last{i}", f"{prefix}{i}@x.example",
                    hook=None, company=f"co-{prefix}{i}")
        people.append(approve(p, co, sv) if sv is not None else p)
    return people, companies


def _routing(people, companies, *, person_vars=None, expire=None) -> dict:
    key = segment_key(people[0], companies[0])[0]
    routing = {
        key: {"campaigns": ["cid-slow"], "require": ["firstName"],
              "require_by_campaign": {"cid-slow": ["firstName", "listing_name",
                                                   "listing_days", "l3_first_name"]}},
        PEOPLE_KEY: [p["id"]["record_id"] for p in people],
        PERSON_CAMPAIGN_KEY: {p["id"]["record_id"]: "cid-slow" for p in people},
    }
    if person_vars is not None:
        routing[PERSON_VARS_KEY] = person_vars
    if expire is not None:
        routing[PERSON_VARS_EXPIRE_KEY] = expire
    return routing


def _run(people, companies, routing, *, dry_run=False):
    attio = _FakeAttio(people, companies, [], dry_run=dry_run)
    inst = _Capturing({"cid-slow": SLOW}, dry_run=dry_run)
    report = Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)
    return report, attio, inst


def _push(report: dict) -> dict:
    return next(s for s in report["ledger"] if s["name"] == "push")


def _stops(stage: dict) -> dict[str, str]:
    return {r["id"]: r["reason"] for r in stage["stopped"]}


# ------------------------------------------------------------ send_vars

def test_reading_send_vars() -> None:
    person = _person("p1", "Mia", "Ruiz", "mia@x.example", company="co-1")
    check("no field -> {}", read_send_vars(person), {})
    for raw in ("", "not json", "[1, 2]", "null"):
        person["values"]["send_vars"] = [{"value": raw}]
        check(f"{raw!r} -> {{}}", read_send_vars(person), {})
    sv = send_vars()
    person["values"]["send_vars"] = [{"value": json.dumps(sv)}]
    check("a JSON object reads back", read_send_vars(person), sv)
    check("written for this campaign -> used", send_vars_for(person, SLOW_NAME), sv)
    check("written for another campaign -> ignored (an older cycle's email)",
          send_vars_for(person, "sales/Leasing/L4/C-suite/11-250/listing-named"), {})
    check("no campaign name -> ignored", send_vars_for(person, None), {})

    junk = {"a": "x", "blank": " ", "none": None, "n": 75, "flag": True, "obj": {"k": 1},
            "_campaign": SLOW_NAME, "_expires_at": FUTURE}
    check("sendable: `_` keys, blanks, nulls, booleans and objects never go; numbers as strings",
          sendable(junk), {"a": "x", "n": "75"})

    check("copy using a listing fact is research-personalized",
          uses_pick_vars({"firstName", "listing_name"}), True)
    check("l3_first_name counts too", uses_pick_vars(["l3_first_name"]), True)
    check("hook-only copy is not (today's hook gate covers it)",
          uses_pick_vars({"firstName", "outreach_hook"}), False)


def test_merge_into_custom_variables() -> None:
    person = _person("p1", "Mia", "Ruiz", "mia@x.example", company="co-1")
    company = _company("co-1")
    base = lead_payload(person, company)
    merged = lead_payload(person, company, send_vars=send_vars())
    check("no send_vars: custom_variables is flatten() exactly",
          base["custom_variables"], flatten(person, company))
    check("send_vars keys land in custom_variables",
          {k: merged["custom_variables"].get(k) for k in LISTING}, LISTING)
    check("`_campaign` / `_expires_at` are never sent",
          {"_campaign", "_expires_at"} & set(merged["custom_variables"]), set())
    check("every flatten() fact is still there",
          {k: merged["custom_variables"][k] for k in base["custom_variables"]},
          base["custom_variables"])
    check("an empty send_vars changes nothing", lead_payload(person, company, send_vars={}), base)

    approve(person, company, send_vars())
    sent = lead_payload(person, company)["custom_variables"]
    check("the send_vars field and review_email never ride a send as themselves",
          {"send_vars", "review_email"} & set(sent), set())
    check("hook_status still rides as before (a flatten() fact today)", sent.get("hook_status"),
          "approved")


def test_send_vars_win_a_clash() -> None:
    person = _person("p1", "Mia", "Ruiz", "mia@x.example", company="co-1", hook="from attio")
    company = _company("co-1")
    clash = {"outreach_hook": "from research", "company_name": "Research Co"}
    for channel in ("Email", "LinkedIn"):
        p = lead_payload(person, company, channel=channel, send_vars=clash)
        check(f"{channel}: send_vars win over flatten() on outreach_hook",
              p["custom_variables"]["outreach_hook"], "from research")
        check(f"{channel}: the clash is in custom_variables only, the built-in keeps Attio's",
              p["company_name"], "Radius Properties")


def test_required_vars_see_send_vars() -> None:
    person = _person("p1", "Mia", "Ruiz", "mia@x.example", company="co-1")
    company = _company("co-1")
    need = ["firstName", "listing_name", "listing_days", "l3_first_name"]
    check("without send_vars the listing facts are missing",
          missing_required(lead_payload(person, company), need),
          ["listing_name", "listing_days", "l3_first_name"])
    payload = lead_payload(person, company, send_vars=send_vars())
    check("with send_vars nothing is missing", missing_required(payload, need), [])
    check("resolve_required reads a send var", resolve_required(payload, "listing_days"), "75")

    options = [("cid-slow", "slow-listing")]
    req = {"cid-slow": need}
    check("cannot_go: a pick short of its facts is blocked",
          cannot_go(person, company, set(), options, req), "missing_variables")
    check("cannot_go: the same pick with its send_vars claims its company slot",
          cannot_go(person, company, set(), options, req, send_vars=send_vars()), None)


# --------------------------------------------------------- the routing file

def test_routing_keys_are_reserved_and_read() -> None:
    """The planner still writes `person_vars` / `person_vars_expire`; only
    `review render` reads them, and `normalize_routing` never mistakes them
    for segments."""
    routing = {"seg / a / b / c / d / e": ["cid-1"], PERSON_VARS_KEY: {"p1": LISTING},
               PERSON_VARS_EXPIRE_KEY: {"p1": FUTURE}}
    check("normalize_routing skips person_vars and person_vars_expire",
          sorted(normalize_routing(routing)), ["seg / a / b / c / d / e"])
    check("person_vars read back", routing_person_vars(routing), {"p1": LISTING})
    check("person_vars_expire read back", routing_person_vars_expire(routing), {"p1": FUTURE})

    junk = {PERSON_VARS_KEY: {"p1": {"a": "x", "blank": " ", "none": None, "n": 75,
                                     "flag": True, "obj": {"k": 1}},
                              "p2": "not a dict", "p3": {"blank": ""}},
            PERSON_VARS_EXPIRE_KEY: {"p1": "garbage", "p2": None}}
    check("blank, null, boolean and non-scalar values are dropped; numbers become strings",
          routing_person_vars(junk), {"p1": {"a": "x", "n": "75"}})
    check("an explicit null expiry is no expiry; anything else is kept for fact_expired",
          routing_person_vars_expire(junk), {"p1": "garbage"})
    check("not a dict -> {}", routing_person_vars({PERSON_VARS_KEY: ["p1"]}), {})


def test_fact_expired_boundaries() -> None:
    now = datetime(2026, 10, 7, 0, 0, tzinfo=timezone.utc)
    check("a date reads as 00:00 UTC that day",
          parse_expiry("2026-10-07"), datetime(2026, 10, 7, tzinfo=timezone.utc))
    check("expiry exactly now is expired (valid only while now < expires_at)",
          fact_expired("2026-10-07", now), True)
    check("a second before expiry is valid", fact_expired("2026-10-07T00:00:01Z", now), False)
    check("an ISO datetime with Z, already past", fact_expired("2026-10-06T23:59:59Z", now), True)
    check("an offset datetime is compared in UTC",
          fact_expired("2026-10-07T02:00:00+02:00", now), True)
    check("a naive datetime is read as UTC", fact_expired("2026-10-07T00:00:01", now), False)
    check("an unreadable expiry fails closed", fact_expired("next tuesday", now), True)
    check("a non-string expiry fails closed", fact_expired(20261007, now), True)


# ----------------------------------------------------------- execute (push)

def test_execute_pushes_send_vars_and_holds_the_rest() -> None:
    people, companies = _people(1, sv=send_vars())
    bare, bare_co = _people(1, prefix="b")
    people, companies = people + bare, companies + bare_co
    routing = _routing(people, companies)
    report, attio, inst = _run(people, companies, routing)
    push = _push(report)
    check("balanced", (report["balanced"], report["unbalanced"]), (True, []))
    check("p0 (approved send_vars) pushed, b0 (no send_vars) held for review",
          (push["passed"], _stops(push)), (1, {"b0": "push:review_pending"}))
    cid, sent = inst.payloads["p0@x.example"]
    check("pushed into the chosen campaign", cid, "cid-slow")
    check("the push carries the send_vars facts",
          {k: sent["custom_variables"].get(k) for k in LISTING}, LISTING)
    check("b0 was never pushed", "b0@x.example" in inst.payloads, False)


def test_pinned_person_routes_after_segment_drift() -> None:
    """2026-10-06 e2e: an attribute in the segment key (outreach_track) was
    edited after the plan was written. A person pinned by person_campaign is
    routed by that campaign through the segment entry that carries it,
    flagged route:segment_rekeyed, never left route:unrouted_segment."""
    people, companies = _people(1, sv=send_vars())
    routing = _routing(people, companies)
    people[0]["values"]["outreach_track"] = [{"option": {"title": "Direct Sale"}}]
    drifted = segment_key(people[0], companies[0])[0]
    check("the edit really moved the segment key", drifted in routing, False)
    report, attio, inst = _run(people, companies, routing)
    route = next(s for s in report["ledger"] if s["name"] == "route")
    check("routed, not unrouted", (route["passed"], _stops(route)), (1, {}))
    check("flagged segment_rekeyed", [f["reason"] for f in route["flags"]],
          ["route:segment_rekeyed"])
    check("pushed into the pinned campaign", inst.payloads["p0@x.example"][0], "cid-slow")


def test_routing_person_vars_never_ride_the_send() -> None:
    """Finding 1 (2026-10-05 review): the send uses the approved
    `send_vars`, never the routing file's newer facts, so a render that
    failed to land can never push text Luka did not see."""
    people, companies = _people(1, sv=send_vars())
    newer = {"listing_name": "9 Oak Ave", "listing_days": "12", "l3_first_name": "Dana"}
    routing = _routing(people, companies, person_vars={"p0": newer},
                       expire={"p0": FUTURE})
    report, _, inst = _run(people, companies, routing)
    check("balanced", report["balanced"], True)
    sent = inst.payloads["p0@x.example"][1]["custom_variables"]
    check("the approved listing goes out, not the routing file's",
          (sent["listing_name"], sent["listing_days"]), ("221 Lime St", "75"))


def test_approved_past_expiry_pushes() -> None:
    """DS-6 (Luka 2026-10-25: "Approved emails dispatch as they are even if
    a week late... the 48h listing-fact expiry must not hold an email Luka
    has approved"): approved + past `_expires_at` -> pushed, with the
    approved facts."""
    people, companies = _people(1, sv=send_vars(expires=PAST))
    fresh, fresh_co = _people(1, prefix="f", sv=send_vars())
    people, companies = people + fresh, companies + fresh_co
    report, attio, inst = _run(people, companies, _routing(people, companies))
    push = _push(report)
    check("balanced", (report["balanced"], report["unbalanced"]), (True, []))
    check("approved + past: p0 pushed like f0, nothing held",
          (_stops(push), push["passed"]), ({}, 2))
    check("held_fact_expired stays 0", report["held_fact_expired"], 0)
    check("p0 enrolled and dequeued",
          (("create", "p0") in attio.log, ("delete", "e-p0") in attio.log), (True, True))
    check("p0's push carries the approved facts",
          {k: inst.payloads["p0@x.example"][1]["custom_variables"].get(k) for k in LISTING}, LISTING)


def test_draft_past_expiry_holds_before_any_write() -> None:
    """DS-6: a draft (never approved) whose facts expired is held
    push:fact_expired before any write; the not-yet-expired draft waits as
    pending. Unapproved emails never change at push time."""
    people, companies = _people(1, sv=send_vars(expires=PAST))
    for p in people:
        p["values"]["hook_status"] = [{"option": {"title": "draft"}}]
    pending, pending_co = _people(1, prefix="d", sv=send_vars())
    for p in pending:
        p["values"]["hook_status"] = [{"option": {"title": "draft"}}]
    fresh, fresh_co = _people(1, prefix="f", sv=send_vars())
    people, companies = people + pending + fresh, companies + pending_co + fresh_co
    report, attio, inst = _run(people, companies, _routing(people, companies))
    push = _push(report)
    check("balanced", (report["balanced"], report["unbalanced"]), (True, []))
    check("draft + past: p0 held push:fact_expired; draft + future: d0 pending; f0 pushed",
          (_stops(push), push["passed"]),
          ({"p0": "push:fact_expired", "d0": "push:review_pending"}, 1))
    check("held_fact_expired counted", report["held_fact_expired"], 1)
    check("no enrollment written for p0 or d0",
          (("create", "p0") in attio.log, ("create", "d0") in attio.log), (False, False))
    check("p0 never pushed", "p0@x.example" in inst.payloads, False)
    check("p0's queue entry stays for the next run", ("delete", "e-p0") in attio.log, False)
    check("f0 enrolled and dequeued as usual",
          (("create", "f0") in attio.log, ("delete", "e-f0") in attio.log), (True, True))
    detail = next(r["detail"] for r in push["stopped"] if r["id"] == "p0")
    check("the stop names the expiry", PAST in detail, True)


def test_send_vars_for_another_campaign_hold() -> None:
    """R4: `send_vars` written for another campaign never ride this one."""
    people, companies = _people(1, sv=send_vars(campaign="content/Leasing/L4/C-suite/11-250/advice"))
    report, _, inst = _run(people, companies, _routing(people, companies))
    check("held push:review_pending, nothing pushed",
          (_stops(_push(report)), inst.payloads), ({"p0": "push:review_pending"}, {}))


def test_routing_without_the_keys_behaves_as_today() -> None:
    """Hook copy and no `send_vars` anywhere: the payload is flatten()
    exactly, nobody is held for expiry or review, and the hook pick pushes
    on today's rule alone."""
    hook = _camp("cid-hook", "podcast/L4/Owner/11-250/guest-invite",
                 "hi {{firstName}}", "{{outreach_hook}} ...")
    person = _person("q0", "Ana", "Bell", "q0@x.example", company="co-q0")
    company = _company("co-q0")
    key = segment_key(person, company)[0]
    routing = {key: ["cid-hook"], PEOPLE_KEY: ["q0"]}
    attio = _FakeAttio([person], [company], [], dry_run=False)
    inst = _Capturing({"cid-hook": hook}, dry_run=False)
    report = Dispatcher(attio, inst, icp=_ICP).execute(routing, write_run_report=False)
    check("balanced", report["balanced"], True)
    check("pushed", (_push(report)["passed"], _stops(_push(report))), (1, {}))
    check("payload custom_variables is flatten() exactly",
          inst.payloads["q0@x.example"][1]["custom_variables"], flatten(person, company))
    check("no R4/R7 holds", (report["held_fact_expired"], report["held_review"]), (0, 0))


def main() -> int:
    for fn in (
        test_reading_send_vars,
        test_merge_into_custom_variables,
        test_send_vars_win_a_clash,
        test_required_vars_see_send_vars,
        test_routing_keys_are_reserved_and_read,
        test_fact_expired_boundaries,
        test_execute_pushes_send_vars_and_holds_the_rest,
        test_pinned_person_routes_after_segment_drift,
    test_routing_person_vars_never_ride_the_send,
        test_approved_past_expiry_pushes,
        test_draft_past_expiry_holds_before_any_write,
        test_send_vars_for_another_campaign_hold,
        test_routing_without_the_keys_behaves_as_today,
    ):
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all send_vars (R4) tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
