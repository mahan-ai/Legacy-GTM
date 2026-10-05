"""
Tests for account_state.py — the shared account sweep state machine.

Mirrors test_ledger.py's shape: module-level FAILURES, a check() that
appends instead of raising, a TESTS tuple, and a __main__ runner. Unit 4
(test_ingest.py) imports TESTS and FAILURES from here the same way it
already does from test_ledger.py, so there is one entry point.

NO NETWORK: hand-built Attio-shaped dicts only, no `Attio()` instance is
ever constructed (only its static `value`/`options`/`record_id` helpers are
used, which need no API key). A fixed `today=date(2026, 9, 14)` is used
everywhere so these tests never drift with the calendar.

    python3 -m tools.ingest.test_account_state
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

from .account_state import (
    ACCOUNT_CAP,
    COOLDOWN_DAYS,
    REPLY_WINDOW_DAYS,
    STATES,
    AccountView,
    account_view,
    as_date,
    slices_collide,
)

FAILURES: list[str] = []

TODAY = date(2026, 9, 14)


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# --------------------------------------------------------------- fixtures

def _person(rid, *, email=None, verified=None, dnc=None, contact_status=None,
            slice_=None, deal=False, persona=None, contact_checked_at=None) -> dict:
    values: dict = {}
    if persona:
        values["persona"] = [{"option": {"title": persona}}]
    if contact_checked_at:
        values["contact_checked_at"] = [{"value": contact_checked_at}]
    if email:
        values["email_addresses"] = [{"email_address": email}]
    if verified:
        values["email_verification"] = [{"option": {"title": verified}}]
    if dnc is not None:
        values["do_not_contact"] = [{"value": dnc}]
    if contact_status:
        values["contact_status"] = [{"option": {"title": contact_status}}]
    if slice_:
        values["slice"] = [{"value": slice_}]
    if deal:
        values["associated_deals"] = [{"target_record_id": "deal-person"}]
    return {"id": {"record_id": rid}, "values": values}


def _company(rid, *, account_status=None, sweep_state=None, dnc=None, deal=False) -> dict:
    values: dict = {}
    if account_status:
        values["account_status"] = [{"option": {"title": account_status}}]
    if sweep_state:
        values["sweep_state"] = [{"option": {"title": sweep_state}}]
    if dnc is not None:
        values["do_not_contact"] = [{"value": dnc}]
    if deal:
        values["associated_deals"] = [{"target_record_id": "deal-company"}]
    return {"id": {"record_id": rid}, "values": values}


def _enrollment(rid, person_id, *, last_contacted=None, first_sent=None,
                replied_date=None, enrolled_date=None, ended_date=None,
                outcome=None, interest_status=None) -> dict:
    values: dict = {"person": [{"target_record_id": person_id}]}
    if last_contacted is not None:
        values["last_contacted"] = [{"value": last_contacted}]
    if first_sent is not None:
        values["first_sent"] = [{"value": first_sent}]
    if replied_date is not None:
        values["replied_date"] = [{"value": replied_date}]
    if enrolled_date is not None:
        values["enrolled_date"] = [{"value": enrolled_date}]
    if ended_date is not None:
        values["ended_date"] = [{"value": ended_date}]
    if outcome:
        values["outcome"] = [{"option": {"title": outcome}}]
    if interest_status:
        values["interest_status"] = [{"option": {"title": interest_status}}]
    return {"id": {"record_id": rid}, "values": values}


# ----------------------------------------------------------------- tests

def test_as_date() -> None:
    check("as_date on a date passes through", as_date(TODAY), TODAY)
    check("as_date parses ISO-prefix string", as_date("2026-09-14T10:00:00Z"), TODAY)
    check("as_date on None", as_date(None), None)
    check("as_date on empty string", as_date(""), None)
    check("as_date on garbage", as_date("not-a-date"), None)


def test_slices_collide() -> None:
    check("Ops/L4 collides with Ops/L4/podcast (conservative)",
          slices_collide("Ops/L4", "Ops/L4/podcast"), True)
    check("Ops/L3/sales does not collide with Ops/L4/sales",
          slices_collide("Ops/L3/sales", "Ops/L4/sales"), False)
    check("Leasing/L2/sales does not collide with Ops/L2/sales",
          slices_collide("Leasing/L2/sales", "Ops/L2/sales"), False)
    check("identical slices collide",
          slices_collide("Ops/L3/sales", "Ops/L3/sales"), True)
    check("blank left is False", slices_collide("", "Ops/L3/sales"), False)
    check("blank right is False", slices_collide("Ops/L3/sales", ""), False)
    check("None left is False", slices_collide(None, "Ops/L3/sales"), False)
    check("None right is False", slices_collide("Ops/L3/sales", None), False)
    check("both None is False", slices_collide(None, None), False)


def test_account_state_blocked() -> None:
    p = _person("p-blocked", email="a@x.com", verified="Verified")

    co_status = _company("co-blocked-status", account_status="Do Not Contact")
    got = account_view(co_status, [p], [], today=TODAY)
    check("account_status Do Not Contact wins over otherwise-Available",
          got.state, "Blocked")
    check("blocked next_sweep None", got.next_sweep, None)
    check("blocked reason names the status", "Do Not Contact" in got.reason, True)

    co_sweep = _company("co-blocked-sweep", sweep_state="Blocked")
    got2 = account_view(co_sweep, [p], [], today=TODAY)
    check("sweep_state Blocked also blocks", got2.state, "Blocked")

    co_dnc = _company("co-blocked-dnc", dnc=True)
    got3 = account_view(co_dnc, [p], [], today=TODAY)
    check("company do_not_contact also blocks", got3.state, "Blocked")


def test_account_state_engaged() -> None:
    p = _person("p-eng-a", email="a@x.com", verified="Verified")

    co_a = _company("co-eng-a")
    enr_interested = _enrollment("enr-eng-a", "p-eng-a", interest_status="Interested")
    got_a = account_view(co_a, [p], [enr_interested], today=TODAY)
    check("(a) interest_status Interested -> Engaged", got_a.state, "Engaged")
    check("Engaged next_sweep None", got_a.next_sweep, None)

    enr_booked = _enrollment("enr-eng-b", "p-eng-a", interest_status="Meeting booked")
    got_b = account_view(_company("co-eng-b"), [p], [enr_booked], today=TODAY)
    check("(b) interest_status Meeting booked -> Engaged", got_b.state, "Engaged")

    co_deal = _company("co-eng-c", deal=True)
    got_c = account_view(co_deal, [], [], today=TODAY)
    check("(c) open deal on company, no enrollment at all -> Engaged", got_c.state, "Engaged")

    p_deal = _person("p-eng-d", email="d@x.com", verified="Verified", deal=True)
    got_d = account_view(_company("co-eng-d"), [p_deal], [], today=TODAY)
    check("(d) open deal on a person -> Engaged", got_d.state, "Engaged")

    # Engaged beats In sequence: an active enrollment that is ALSO Interested.
    p_e = _person("p-eng-e", email="e@x.com", verified="Verified")
    enr_e = _enrollment("enr-eng-e", "p-eng-e", interest_status="Interested",
                         last_contacted=TODAY - timedelta(days=1))
    got_e = account_view(_company("co-eng-e"), [p_e], [enr_e], today=TODAY)
    check("Engaged beats In sequence", got_e.state, "Engaged")


def test_account_state_in_sequence() -> None:
    co = _company("co-seq")
    p = _person("p-seq", email="a@x.com", verified="Verified")
    enr = _enrollment("enr-seq", "p-seq", last_contacted=TODAY - timedelta(days=2),
                       outcome="Active")
    got = account_view(co, [p], [enr], today=TODAY)
    check("state In sequence", got.state, "In sequence")
    check("active_person_ids holds that person", got.active_person_ids, ("p-seq",))

    last_send = TODAY - timedelta(days=2)
    reply_window_end = last_send + timedelta(days=REPLY_WINDOW_DAYS)
    cooldown_end = reply_window_end + timedelta(days=COOLDOWN_DAYS)
    check("next_sweep == cooldown_end", got.next_sweep, cooldown_end)
    check("last_send is the enrollment's activity", got.last_send, last_send)


def test_account_state_cooling() -> None:
    co = _company("co-cool")
    p = _person("p-cool", email="a@x.com", verified="Verified")
    enr = _enrollment("enr-cool", "p-cool",
                       ended_date=TODAY - timedelta(days=5),
                       last_contacted=TODAY - timedelta(days=12))
    got = account_view(co, [p], [enr], today=TODAY)
    check("state Cooling", got.state, "Cooling")
    check("next_sweep == today+9", got.next_sweep, TODAY + timedelta(days=9))
    check("no one active while cooling", got.active_person_ids, ())

    # Boundary: today == cooldown_end is NOT Cooling (strict `<`).
    seq_end = TODAY - timedelta(days=COOLDOWN_DAYS)  # cooldown_end lands exactly on TODAY
    p2 = _person("p-cool-boundary", email="b@x.com", verified="Verified")
    enr2 = _enrollment("enr-cool-boundary", "p-cool-boundary",
                        ended_date=seq_end,
                        last_contacted=seq_end - timedelta(days=10))
    got2 = account_view(_company("co-cool-boundary"), [p2], [enr2], today=TODAY)
    check("boundary today == cooldown_end is not Cooling", got2.state != "Cooling", True)
    check("boundary lands Available (emailable person present)", got2.state, "Available")


def test_account_state_stale_active_is_not_in_sequence() -> None:
    """THE REGRESSION: outcome 'Active' with no recent activity must never
    freeze an account In sequence. 10,118 real enrollment rows sit at
    outcome Active because their campaigns were paused, not completed."""
    co = _company("co-stale")
    p_stale = _person("p-stale-actor", email="a@x.com", verified="Verified")
    enr = _enrollment("enr-stale", "p-stale-actor",
                       last_contacted=TODAY - timedelta(days=90), outcome="Active")
    got = account_view(co, [p_stale], [enr], today=TODAY)
    check("stale Active enrollment is NOT In sequence", got.state, "Available")
    check("active_person_ids is empty despite outcome Active", got.active_person_ids, ())


def test_account_state_exhausted() -> None:
    co = _company("co-exh")

    got = account_view(co, [], [], today=TODAY)
    check("no emailable people, incoming 0 -> Exhausted", got.state, "Exhausted")
    check("Exhausted next_sweep None", got.next_sweep, None)

    got_incoming = account_view(co, [], [], today=TODAY, incoming_emailable=1)
    check("same account, incoming_emailable=1 -> Available", got_incoming.state, "Available")

    p_risky = _person("p-exh-risky", email="r@x.com", verified="Risky")
    got_risky = account_view(co, [p_risky], [], today=TODAY)
    check("unverified/Risky-only email does not count -> still Exhausted",
          got_risky.state, "Exhausted")

    p_dnc = _person("p-exh-dnc", email="d@x.com", verified="Verified", dnc=True)
    got_dnc = account_view(co, [p_dnc], [], today=TODAY)
    check("do_not_contact person with a Verified email does not count -> Exhausted",
          got_dnc.state, "Exhausted")


def test_account_state_banked_people_are_supply() -> None:
    """I1 (2026-10-05): banked target people with no email yet are supply.
    Emails are looked up only for picks, so a freshly found account (every
    person banked with a persona, none with an email) is Available."""
    co = _company("co-bank")
    fresh = [_person("p-bank-1", persona="C-suite"),
             _person("p-bank-2", persona="Leasing manager")]
    got = account_view(co, fresh, [], today=TODAY)
    check("fresh-found account, all banked, no email -> Available", got.state, "Available")
    check("both banked people counted", got.bankable_people, 2)
    check("verified/catch-all untouched", (got.verified_people, got.catch_all_people), (0, 0))

    risky = _person("p-bank-risky", email="r@x.com", verified="Risky", persona="C-suite")
    check("persona + Risky email: banked supply -> Available",
          account_view(co, [risky], [], today=TODAY).state, "Available")

    old_check = _person("p-bank-old", persona="C-suite",
                        contact_checked_at=(TODAY - timedelta(days=30)).isoformat())
    check("lookup failed 30+ days ago: supply again -> Available",
          account_view(co, [old_check], [], today=TODAY).state, "Available")

    verified = _person("p-bank-v", email="v@x.com", verified="Verified", persona="C-suite")
    got_v = account_view(co, [verified], [], today=TODAY)
    check("a Verified persona person counts once, as verified",
          (got_v.verified_people, got_v.bankable_people), (1, 0))


def test_account_state_banked_not_supply() -> None:
    """The banked people who are NOT supply leave the account Exhausted."""
    co = _company("co-bank-no")
    recent = _person("p-nb-recent", persona="C-suite",
                     contact_checked_at=(TODAY - timedelta(days=5)).isoformat())
    got = account_view(co, [recent], [], today=TODAY)
    check("no email, lookup failed 5 days ago -> Exhausted", got.state, "Exhausted")
    check("recent failed lookup not counted", got.bankable_people, 0)

    no_persona = _person("p-nb-none")
    check("no persona, no email -> Exhausted",
          account_view(co, [no_persona], [], today=TODAY).state, "Exhausted")
    dnc = _person("p-nb-dnc", persona="C-suite", dnc=True)
    check("do-not-contact banked person -> Exhausted",
          account_view(co, [dnc], [], today=TODAY).state, "Exhausted")
    unreachable = _person("p-nb-unsub", persona="C-suite", contact_status="Unsubscribed")
    check("unreachable banked person -> Exhausted",
          account_view(co, [unreachable], [], today=TODAY).state, "Exhausted")

    # C6 mirror: contacted inside 90 days (an enrollment past its reply
    # window and cooldown) or ever replied is not supply.
    contacted = _person("p-nb-contacted", persona="C-suite")
    enr_old = _enrollment("enr-nb-1", "p-nb-contacted",
                          first_sent=(TODAY - timedelta(days=40)).isoformat(),
                          ended_date=(TODAY - timedelta(days=30)).isoformat())
    check("banked, contacted 40 days ago, no email -> Exhausted",
          account_view(co, [contacted], [enr_old], today=TODAY).state, "Exhausted")
    enr_older = _enrollment("enr-nb-2", "p-nb-contacted",
                            first_sent=(TODAY - timedelta(days=120)).isoformat(),
                            ended_date=(TODAY - timedelta(days=110)).isoformat())
    check("banked, contacted 120 days ago, no reply -> Available",
          account_view(co, [contacted], [enr_older], today=TODAY).state, "Available")
    enr_replied = _enrollment("enr-nb-3", "p-nb-contacted",
                              first_sent=(TODAY - timedelta(days=120)).isoformat(),
                              replied_date=(TODAY - timedelta(days=118)).isoformat(),
                              ended_date=(TODAY - timedelta(days=110)).isoformat())
    check("banked, replied once (120 days ago) -> Exhausted",
          account_view(co, [contacted], [enr_replied], today=TODAY).state, "Exhausted")


def test_account_state_available() -> None:
    co = _company("co-avail")
    p = _person("p-avail", email="a@x.com", verified="Verified")
    got = account_view(co, [p], [], today=TODAY)
    check("clean account, one Verified person, no enrollments -> Available",
          got.state, "Available")
    check("Available next_sweep None", got.next_sweep, None)


def test_account_cap_and_slices() -> None:
    co = _company("co-cap")
    slices = ("Ops/L3/sales", "Leasing/L2/sales", "Maintenance/L2/sales", "Ops/L4/podcast")
    people, enrollments = [], []
    for i, sl in enumerate(slices):
        pid = f"p-cap-{i}"
        people.append(_person(pid, email=f"{pid}@x.com", verified="Verified", slice_=sl))
        enrollments.append(_enrollment(f"enr-cap-{i}", pid,
                                        last_contacted=TODAY - timedelta(days=1)))

    got_4 = account_view(co, people, enrollments, today=TODAY)
    check("4 active people -> at_cap True", got_4.at_cap, True)
    check("4 distinct active slices captured", len(got_4.active_slices), 4)
    check("ACCOUNT_CAP is 4", ACCOUNT_CAP, 4)

    got_3 = account_view(co, people[:3], enrollments[:3], today=TODAY)
    check("3 active people -> at_cap False", got_3.at_cap, False)

    check("slice_is_active True on a colliding slice",
          got_4.slice_is_active("Ops/L3/sales"), True)
    check("slice_is_active False on a different function",
          got_4.slice_is_active("Leasing/L3/sales"), False)


def test_account_state_never_sent_is_ignored() -> None:
    """The 2026-09-16 fix: an enrollment closed `outcome = 'Never sent'`
    (dispatch.PUSH_FAILED_ENROLLMENT_OUTCOME — the row was written before a
    provider push that then failed, so no email ever went out) must count
    for NOTHING in state derivation: no In sequence, no Engaged, no Cooling,
    no last-touch recency. Mirrors the 22-account cohort-repair incident in
    decisions.md."""
    # (a) A company whose ONLY enrollment is Never sent, enrolled_date
    # today -> Available (would read In sequence under the old bug, since
    # today is well within REPLY_WINDOW_DAYS of `enrolled_date`).
    p_a = _person("p-never-a", email="a@x.com", verified="Verified")
    enr_a = _enrollment("enr-never-a", "p-never-a",
                         enrolled_date=TODAY, outcome="Never sent")
    got_a = account_view(_company("co-never-a"), [p_a], [enr_a], today=TODAY)
    check("(a) Never sent alone, enrolled today -> Available", got_a.state, "Available")
    check("(a) active_person_ids empty", got_a.active_person_ids, ())
    check("(a) last_send is None (Never sent contributes no activity)",
          got_a.last_send, None)

    # (b) One Never sent enrollment plus one genuinely Active enrollment on
    # a DIFFERENT person at the same account -> In sequence, driven by the
    # Active one alone; the Never sent row still contributes nothing.
    p_b1 = _person("p-never-b1", email="b1@x.com", verified="Verified")
    p_b2 = _person("p-never-b2", email="b2@x.com", verified="Verified")
    enr_b_never = _enrollment("enr-never-b1", "p-never-b1",
                               enrolled_date=TODAY, outcome="Never sent")
    enr_b_active = _enrollment("enr-never-b2", "p-never-b2",
                                last_contacted=TODAY - timedelta(days=1),
                                outcome="Active")
    got_b = account_view(_company("co-never-b"), [p_b1, p_b2],
                          [enr_b_never, enr_b_active], today=TODAY)
    check("(b) In sequence, driven by the Active enrollment", got_b.state, "In sequence")
    check("(b) active_person_ids holds only the Active person",
          got_b.active_person_ids, ("p-never-b2",))

    # (c) A Never sent enrollment that ALSO carries a replied_date and an
    # Engaged interest_status (should not happen in practice — dispatch
    # never sets both — but if it does, treat it as Never sent: still
    # ignored entirely, never Engaged, never a recency contributor).
    p_c = _person("p-never-c", email="c@x.com", verified="Verified")
    enr_c = _enrollment("enr-never-c", "p-never-c",
                         enrolled_date=TODAY - timedelta(days=1),
                         replied_date=TODAY, interest_status="Interested",
                         outcome="Never sent")
    got_c = account_view(_company("co-never-c"), [p_c], [enr_c], today=TODAY)
    check("(c) Never sent wins even with a replied_date/interest_status -> Available",
          got_c.state, "Available")
    check("(c) not Engaged despite interest_status=Interested on the row",
          got_c.state != "Engaged", True)
    check("(c) active_person_ids empty", got_c.active_person_ids, ())

    # (d) Existing fixture unchanged: a stale Active enrollment (the
    # pre-existing regression) is still Available, not affected by the
    # Never sent filter running alongside it.
    co_d = _company("co-never-d")
    p_d = _person("p-never-d", email="d@x.com", verified="Verified")
    enr_d = _enrollment("enr-never-d", "p-never-d",
                         last_contacted=TODAY - timedelta(days=90), outcome="Active")
    got_d = account_view(co_d, [p_d], [enr_d], today=TODAY)
    check("(d) unaffected stale-Active fixture still Available", got_d.state, "Available")


def test_account_state_no_company() -> None:
    got = account_view(None, [], [], today=TODAY)
    check("account_view(None, [], []) -> Available", got.state, "Available")
    check("no-company Available carries next_sweep None", got.next_sweep, None)
    check("no-company view still shape-checks as an AccountView",
          isinstance(got, AccountView), True)
    check("state is one of the closed STATES", got.state in STATES, True)


TESTS = (
    test_as_date,
    test_slices_collide,
    test_account_state_blocked,
    test_account_state_engaged,
    test_account_state_in_sequence,
    test_account_state_cooling,
    test_account_state_stale_active_is_not_in_sequence,
    test_account_state_never_sent_is_ignored,
    test_account_state_exhausted,
    test_account_state_banked_people_are_supply,
    test_account_state_banked_not_supply,
    test_account_state_available,
    test_account_cap_and_slices,
    test_account_state_no_company,
)


def main() -> int:
    for fn in TESTS:
        fn()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} account_state tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
