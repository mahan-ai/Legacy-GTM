"""
Tests for WP6b's pre-flight gate: the five new lead checks (account state,
stale bench verification, hook approval, catch-all cap, workspace lead cap),
the fetchers that feed them, and the capacity report.

Self-contained by design (context/process/loop-ledger.md, WP6b unit split):
own `_person`/`_company`/`_account_view` fixture helpers, own `check()`
collecting into `FAILURES`, a `TESTS` tuple and `main()` — the same shape as
`test_account_state.py`. Does NOT import `test_ingest.py` (that file's own
fixtures predate `hook_status`/`bench`/account-state gating and are owned by
other units in this same work package).

No network: every case here hand-builds Attio-shaped dicts, or a tiny stub
client with just the methods `preflight.py`'s fetchers call. `Gates` is
built directly rather than through `check_leads`'s auto-fetch wherever a
test wants one specific fact fixed (account_views, lead_cap) without
needing a stub Instantly/Attio at all.

    python3 -m tools.ingest.test_preflight            # tests only
    python3 -m tools.ingest.test_preflight --report   # + the evidence file
"""
from __future__ import annotations

import sys
from datetime import date, timedelta

from .account_state import AccountView
from .ledger import Ledger
from .preflight import (
    CHANNEL_ACCOUNT_CAP,
    COPY_PENDING,
    EM_DASH,
    Gates,
    HEALTHY_ACCOUNT_STATUS,
    HOOK_APPROVED,
    Lead,
    STALE_VERIFICATION_DAYS,
    WORKSPACE_LEAD_CAP,
    check_leads,
    copy_required_vars,
    copy_variables,
    fetch_account_views,
    fetch_lead_cap,
    fetch_live_senders,
    fleet_capacity,
    judge_batch,
    judge_campaign,
    judge_lead,
    linkedin_key,
    report as preflight_report,
    seat_report,
    spec_from_campaign_steps,
    verification_age_days,
)
from .provider import Account as PAccount, Campaign as PCampaign, Step, Variant
from .reasons import (
    ACCOUNT_STATE_TO_GATE_CODE,
    FLAGS,
    PREFLIGHT_CODE,
    PREFLIGHT_FLAG_CODE,
    PREFLIGHT_PRECEDENCE,
    REASONS,
)
from .report import now_iso, write_report
from .test_run_isolation import isolated_runs, real_runs_snapshot

FAILURES: list[str] = []

# Fixed "today" so bench-age arithmetic never drifts with the calendar
# (account_state's own tests use the same trick).
TODAY = date(2026, 9, 15)

_ICP = {"niche": "Property Management", "size_bands": ["11-50", "51-250"],
       "size_blank": "pass_flagged", "require_target_level": True}


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ---------------------------------------------------------------- fixtures

def _person(rid, first="Dana", last="Whitfield", email="dana@x.example", *,
           verified="Verified", verified_from=None, company=None,
           hook="saw the panel", hook_status=None, bench=None,
           seniority="Owner/Founder", target_level="L4", slice=None,
           linkedin=None, do_not_contact=None, location=None) -> dict:
    values: dict = {
        "name": [{"first_name": first, "last_name": last,
                  "full_name": f"{first} {last}".strip()}],
    }
    if seniority:
        values["seniority"] = [{"option": {"title": seniority}}]
    if target_level:
        values["target_level"] = [{"option": {"title": target_level}}]
    if email:
        values["email_addresses"] = [{"email_address": email}]
    if verified:
        entry: dict = {"option": {"title": verified}}
        if verified_from:
            entry["active_from"] = verified_from
        values["email_verification"] = [entry]
    if company:
        values["company"] = [{"target_object": "companies", "target_record_id": company}]
    if hook:
        values["outreach_hook"] = [{"value": hook}]
    if hook_status:
        values["hook_status"] = [{"option": {"title": hook_status}}]
    if bench is not None:
        values["bench"] = [{"value": bench}]
    if slice is not None:
        values["slice"] = [{"value": slice}]
    if linkedin is not None:
        values["linkedin"] = [{"value": linkedin}]
    if do_not_contact is not None:
        values["do_not_contact"] = [{"value": do_not_contact}]
    if location is not None:
        # WPU9: the raw `primary_location` shape `preflight._recipient_state_
        # country` reads for the LinkedIn timezone gate — `(region,
        # country_code)`, either half allowed to be None, exactly as an
        # under-enriched Attio record presents it. An ABSENT
        # `primary_location` (the default) is the common case and means
        # "no state, country defaults to US", which passes.
        region, country_code = location
        loc_entry: dict = {}
        if region:
            loc_entry["region"] = region
        if country_code:
            loc_entry["country_code"] = country_code
        values["primary_location"] = [loc_entry]
    return {"id": {"record_id": rid}, "values": values}


def _company(rid, name=None, *, size="11-50", niche="Property Management") -> dict:
    values: dict = {"name": [{"value": name or rid}]}
    if niche:
        values["niche"] = [{"option": {"title": niche}}]
    if size:
        values["employee_range"] = [{"option": {"title": size}}]
    return {"id": {"record_id": rid}, "values": values}


def _account_view(state: str, *, reason="test", next_sweep=None,
                  verified_people=1, active_person_ids=(), active_slices=()) -> AccountView:
    """A minimal, hand-built `AccountView` — the shape `account_state.py`
    itself would compute, without needing real people/enrollment rows."""
    return AccountView(state=state, next_sweep=next_sweep, reason=reason,
                       active_person_ids=tuple(active_person_ids),
                       active_slices=tuple(active_slices),
                       verified_people=verified_people, catch_all_people=0,
                       last_send=None, sequence_end=None)


class _StubInstantly:
    """Just the two methods `preflight.py`'s fetchers call. `has_analytics`
    lets a case simulate a client built before `campaign_analytics`
    existed — `fetch_lead_cap` must treat that the same as no key, never
    raise (see the docstring on `fetch_lead_cap`)."""

    def __init__(self, *, api_key="k", analytics=None, has_analytics=True,
                membership=None):
        self.api_key = api_key
        self._membership = membership or {}
        if has_analytics:
            self.campaign_analytics = lambda: (analytics if analytics is not None else [])

    def leads_by_email(self, emails):
        wanted = {e.lower() for e in emails}
        return {e: set(v) for e, v in self._membership.items() if e in wanted}


class _StubAttio:
    """Just `referencing()`, filtered the same way the real Attio (and
    `_FakeAttio` in test_ingest.py) does: a record matches when one of its
    `attribute` entries points at a wanted id."""

    def __init__(self, people=(), enrollments=()):
        self._records = {"people": list(people), "campaign_enrollments": list(enrollments)}
        self.calls: list[tuple[str, str, tuple]] = []

    def referencing(self, obj, attribute, ids, target_object="people"):
        ids = list(dict.fromkeys(i for i in ids if i))
        self.calls.append((obj, attribute, tuple(ids)))
        out = []
        for r in self._records[obj]:
            entries = (r.get("values") or {}).get(attribute) or []
            if any(e.get("target_record_id") in ids for e in entries):
                out.append(r)
        return out


# ---------------------------------------------------------- verification age

def test_verification_age_days() -> None:
    no_entry = _person("p1", verified=None)
    check("no email_verification entry -> None", verification_age_days(no_entry, TODAY), None)

    no_active_from = _person("p2", verified="Verified")
    check("entry with no active_from -> None",
          verification_age_days(no_active_from, TODAY), None)

    exactly_30 = _person("p3", verified="Verified",
                         verified_from=(TODAY - timedelta(days=30)).isoformat())
    check("exactly 30 days ago", verification_age_days(exactly_30, TODAY), 30)

    thirty_one = _person("p4", verified="Verified",
                         verified_from=(TODAY - timedelta(days=31)).isoformat())
    check("31 days ago", verification_age_days(thirty_one, TODAY), 31)

    unparseable = _person("p5", verified="Verified")
    unparseable["values"]["email_verification"][0]["active_from"] = "not-a-date"
    check("unparseable active_from -> None", verification_age_days(unparseable, TODAY), None)

    # Only the first 10 characters matter — a full timestamp still parses.
    timestamp = _person("p6", verified="Verified",
                        verified_from=(TODAY - timedelta(days=5)).isoformat() + "T09:00:00Z")
    check("timestamp truncates to the date", verification_age_days(timestamp, TODAY), 5)


# ---------------------------------------------------- judge_lead: no gates

def test_judge_lead_no_gates_unchanged() -> None:
    """THE NON-BREAKING RULE: `judge_lead` called without `gates` (the
    default) must never emit a WP6b code, even when the underlying fact
    (an unapproved hook, a benched-and-stale email) would fail the gated
    check. The five existing checks are the only ones that can ever fire.

    Every lead here carries a company matching `_ICP` on purpose — a bare
    `company=None` lead always flags `icp:new company` (`qualify.py`), which
    would just be noise unrelated to what this test is checking.
    """
    co = _company("co-nogates")

    clean = Lead(person=_person("p-clean", company="co-nogates"), company=co)
    check("clean lead, no gates", judge_lead(clean, icp=_ICP, in_campaigns=set()), ([], []))

    # Has a hook, needs one, no hook_status at all — WOULD fail
    # hook_not_approved if gates were given (see the next test).
    needs_hook_unapproved = Lead(
        person=_person("p-hook-noapprove", company="co-nogates"), company=co, needs_hook=True)
    check("needs_hook + no hook_status, no gates: still passes",
          judge_lead(needs_hook_unapproved, icp=_ICP, in_campaigns=set()), ([], []))

    # Benched, verification 90 days old — WOULD fail stale_verification if
    # gates were given.
    stale_no_gates = Lead(
        person=_person("p-stale-nogates", company="co-nogates", bench=True,
                       verified_from=(TODAY - timedelta(days=90)).isoformat()),
        company=co)
    check("benched + stale, no gates: still passes",
          judge_lead(stale_no_gates, icp=_ICP, in_campaigns=set()), ([], []))

    # A company whose account_state would read Blocked — WOULD fail
    # account_blocked if gates carried its view.
    blocked_co = _company("co-blocked-nogates")
    blocked_no_gates = Lead(person=_person("p-blocked-nogates", company="co-blocked-nogates"),
                            company=blocked_co)
    check("blockable account, no gates: still passes",
          judge_lead(blocked_no_gates, icp=_ICP, in_campaigns=set()), ([], []))

    # A lead with no company at all still gets nothing new — just the
    # pre-existing `icp:new company` flag `qualify.py` always gives one.
    no_company = Lead(person=_person("p-nocompany-nogates"), company=None)
    check("no company at all, no gates: only the pre-existing icp flag",
          judge_lead(no_company, icp=_ICP, in_campaigns=set()),
          ([], [("icp", "icp: new company, facts pending")]))

    # Explicit gates=None (the CLI/unit-test spelling) behaves identically
    # to simply omitting the keyword.
    check("gates=None matches the default",
          judge_lead(clean, icp=_ICP, in_campaigns=set(), gates=None), ([], []))


def test_judge_lead_first_name_reads_full_name() -> None:
    """Bug sweep 2026-10-09 #11: Attio holds WL Bill Sisson as first "WL",
    last "Sisson", full "WL Bill Sisson", and the email opened "Hi WL,".
    `judge_lead` judges the first name against the record's full name, so
    initials before another given name, and a full name that is not a
    person, hold `first_name`; "AJ Smith" still goes."""
    co = _company("co-names")
    for first, last, full, held in (("WL", "Sisson", "WL Bill Sisson", True),
                                    ("AJ", "Smith", "AJ Smith", False),
                                    ("John", "Doe", "John Doe", True),
                                    ("Circle", "Homes", "Circle Point Homes", True),
                                    ("Brittney", "undefined", "Brittney undefined", True)):
        person = _person(f"p-{first.lower()}", first, last, company="co-names")
        person["values"]["name"][0]["full_name"] = full
        failures, _ = judge_lead(Lead(person=person, company=co), icp=_ICP, in_campaigns=set())
        check(f"{full!r}: first_name held", [c for c, _ in failures] == ["first_name"], held)


def test_judge_lead_size_rule10() -> None:
    """Dispatch preflight's ICP gate uses the one size rule
    (`size_rule.size_band`, Luka 2026-10-21, Rule 10): an In ICP account a
    vendor sized 1-10 passes, In ICP at 251-1K holds `icp: size ... out of
    band`, and an unverified (blank icp_status) 1-10 account still holds."""
    def co(rid, size, icp=None):
        c = _company(rid, size=size)
        if icp:
            c["values"]["icp_status"] = [{"option": {"title": icp}}]
        return c

    def judge(company):
        person = _person("p-size", company=company["id"]["record_id"])
        return judge_lead(Lead(person=person, company=company), icp=_ICP, in_campaigns=set())

    check("preflight: In ICP + 1-10 passes", judge(co("co-r10a", "1-10", "In ICP")), ([], []))
    check("preflight: In ICP + blank size passes, no size flag", judge(co("co-r10b", None, "In ICP")), ([], []))
    check("preflight: In ICP + 251-1K holds",
          judge(co("co-r10c", "251-1K", "In ICP"))[0], [("icp", "icp: size 251-1K out of band")])
    check("preflight: blank icp_status + 1-10 holds",
          judge(co("co-r10d", "1-10"))[0], [("icp", "icp: size 1-10 out of band")])


# --------------------------------------------------------- account state

def test_judge_lead_account_state() -> None:
    co_blocked = _company("co-blocked")
    co_engaged = _company("co-engaged")
    co_cooling = _company("co-cooling")
    co_seq = _company("co-inseq")
    co_exhausted = _company("co-exhausted")
    co_available = _company("co-avail")
    co_unknown = _company("co-not-in-views")

    views = {
        "co-blocked": _account_view("Blocked", reason="account_status=Do Not Contact"),
        "co-engaged": _account_view("Engaged", reason="interest_status=Interested"),
        "co-cooling": _account_view("Cooling",
                                    reason="sequence ended 2026-09-01, cooldown to 2026-09-20",
                                    next_sweep=date(2026, 9, 20)),
        "co-inseq": _account_view("In sequence", reason="last send 2026-09-12"),
        "co-exhausted": _account_view("Exhausted", reason="0 emailable", verified_people=0),
        "co-avail": _account_view("Available", reason="1 verified"),
    }
    gates = Gates(today=TODAY, account_views=views)

    def lead_for(company_id, company) -> Lead:
        return Lead(person=_person(f"p-{company_id}", company=company_id), company=company)

    f, fl = judge_lead(lead_for("co-blocked", co_blocked), icp=_ICP, in_campaigns=set(),
                       gates=gates)
    check("Blocked fails with the gate code", [c for c, _ in f], ["account_blocked"])
    check("Blocked reason names the state and the account_state reason",
          ("Blocked" in f[0][1], "Do Not Contact" in f[0][1]), (True, True))

    f, _ = judge_lead(lead_for("co-engaged", co_engaged), icp=_ICP, in_campaigns=set(),
                      gates=gates)
    check("Engaged fails with the gate code", [c for c, _ in f], ["account_engaged"])

    f, _ = judge_lead(lead_for("co-cooling", co_cooling), icp=_ICP, in_campaigns=set(),
                      gates=gates)
    check("Cooling fails with the gate code", [c for c, _ in f], ["account_cooling"])
    check("Cooling reason includes next_sweep", "next sweep 2026-09-20" in f[0][1], True)

    check("In sequence passes", judge_lead(lead_for("co-inseq", co_seq), icp=_ICP,
                                           in_campaigns=set(), gates=gates), ([], []))
    check("Exhausted passes — the lead in hand IS the emailable person",
          judge_lead(lead_for("co-exhausted", co_exhausted), icp=_ICP, in_campaigns=set(),
                    gates=gates), ([], []))
    check("Available passes", judge_lead(lead_for("co-avail", co_available), icp=_ICP,
                                         in_campaigns=set(), gates=gates), ([], []))

    # Not in the fetched views at all: a flag, never a failure.
    f, fl = judge_lead(lead_for("co-not-in-views", co_unknown), icp=_ICP, in_campaigns=set(),
                       gates=gates)
    check("unknown account flags, does not fail", (f, [c for c, _ in fl]), ([], ["account_unknown"]))

    # gates given but account_views itself is None: the check cannot run at
    # all (a caller that fetched a lead-cap but not account views, say).
    gates_no_views = Gates(today=TODAY)
    check("gates present, account_views None: check does not run",
          judge_lead(lead_for("co-blocked", co_blocked), icp=_ICP, in_campaigns=set(),
                    gates=gates_no_views), ([], []))

    # A lead with no company at all has nothing to look up — only the
    # pre-existing `icp:new company` flag fires (qualify.py, unrelated to
    # this check).
    check("no company: account check never runs, just the pre-existing icp flag",
          judge_lead(Lead(person=_person("p-nocompany"), company=None), icp=_ICP,
                    in_campaigns=set(), gates=gates),
          ([], [("icp", "icp: new company, facts pending")]))


# ------------------------------------------------- account cap / slice active

def test_judge_lead_account_cap_and_slice_active() -> None:
    """Review fix (2026-09-15): an 'In sequence' account used to pass
    `judge_lead` unconditionally, so a queued lead judged weeks after the
    account hit its 4-person cap, or whose slice was already active there,
    slipped straight through the gate — even though `screen.py` already
    catches the identical case at ingest time (`_account_codes`). These
    mirror that fix at the gate layer, over the same `AccountView.at_cap` /
    `slice_is_active` the screen already uses.
    """
    co_cap = _company("co-cap")
    at_cap_view = _account_view(
        "In sequence", reason="4 active",
        active_person_ids=("act-1", "act-2", "act-3", "act-4"),
        active_slices=("Ops/L3/sales",) * 4)
    gates = Gates(today=TODAY, account_views={"co-cap": at_cap_view})

    fifth = Lead(person=_person("p-fifth", company="co-cap"), company=co_cap)
    f, _ = judge_lead(fifth, icp=_ICP, in_campaigns=set(), gates=gates)
    check("a 5th person at a capped account fails account_cap",
          [c for c, _ in f], ["account_cap"])
    check("account_cap names the current count and the cap",
          ("4 already active" in f[0][1], "cap 4" in f[0][1]), (True, True))

    co_slice = _company("co-slice")
    slice_view = _account_view(
        "In sequence", reason="1 active",
        active_person_ids=("act-1",), active_slices=("Leasing/L2/sales",))
    gates2 = Gates(today=TODAY, account_views={"co-slice": slice_view})

    same_slice = Lead(person=_person("p-sameslice", company="co-slice",
                                     slice="Leasing/L2/sales"), company=co_slice)
    f2, _ = judge_lead(same_slice, icp=_ICP, in_campaigns=set(), gates=gates2)
    check("a same-slice lead at a non-capped account fails slice_active, not account_cap",
          [c for c, _ in f2], ["slice_active"])

    diff_slice = Lead(person=_person("p-diffslice", company="co-slice",
                                     slice="Ops/L3/sales"), company=co_slice)
    check("a different-slice lead at a non-capped, non-colliding account passes",
          judge_lead(diff_slice, icp=_ICP, in_campaigns=set(), gates=gates2), ([], []))

    no_slice = Lead(person=_person("p-noslice", company="co-slice"), company=co_slice)
    check("a lead with no slice at all: slice_active never fires on a falsy candidate "
         "(nothing to compare — same posture as the pre-existing checks)",
          judge_lead(no_slice, icp=_ICP, in_campaigns=set(), gates=gates2), ([], []))

    # Cross-run catch-all cap: an already-active Catch-all person at the
    # account blocks a SECOND Catch-all lead even across separate runs —
    # the thing `judge_batch`'s same-run-only `catch_all_kept` can't see.
    co_ca = _company("co-ca-active")
    ca_view = _account_view("In sequence", reason="1 active",
                            active_person_ids=("act-ca",))
    gates3 = Gates(today=TODAY, account_views={"co-ca-active": ca_view},
                   catch_all_active={"co-ca-active": True})
    new_catch_all = Lead(person=_person("p-newca", company="co-ca-active",
                                        verified="Catch-all"), company=co_ca)
    f3, _ = judge_lead(new_catch_all, icp=_ICP, in_campaigns=set(), gates=gates3)
    check("a new Catch-all lead at an account with one already active fails catch_all_cap",
          [c for c, _ in f3], ["catch_all_cap"])

    new_verified = Lead(person=_person("p-newverified", company="co-ca-active"), company=co_ca)
    check("a Verified lead (not Catch-all) at the same account is unaffected",
          judge_lead(new_verified, icp=_ICP, in_campaigns=set(), gates=gates3), ([], []))

    gates_no_catch_all = Gates(today=TODAY, account_views={"co-ca-active": ca_view})
    check("catch_all_active not fetched (None): the cross-run check never runs",
          judge_lead(new_catch_all, icp=_ICP, in_campaigns=set(), gates=gates_no_catch_all),
          ([], []))


# --------------------------------------------------------- stale verification

def test_judge_lead_stale_verification() -> None:
    # A company matching `_ICP` throughout, so the pre-existing
    # `icp:new company` flag (`company=None`) never muddies these results.
    co = _company("co-stale-tests")
    gates = Gates(today=TODAY)

    def person(rid, **kw):
        return _person(rid, company="co-stale-tests", **kw)

    fresh = Lead(person=person("p-fresh", bench=True,
                               verified_from=(TODAY - timedelta(days=10)).isoformat()),
                company=co)
    check("benched, 10 days old: passes", judge_lead(fresh, icp=_ICP, in_campaigns=set(),
                                                      gates=gates), ([], []))

    boundary = Lead(person=person("p-boundary", bench=True,
                                  verified_from=(TODAY - timedelta(days=30)).isoformat()),
                    company=co)
    check("benched, exactly 30 days: passes", judge_lead(boundary, icp=_ICP, in_campaigns=set(),
                                                          gates=gates), ([], []))

    stale = Lead(person=person("p-stale", bench=True,
                               verified_from=(TODAY - timedelta(days=31)).isoformat()),
                company=co)
    f, fl = judge_lead(stale, icp=_ICP, in_campaigns=set(), gates=gates)
    check("benched, 31 days: fails", [c for c, _ in f], ["stale_verification"])
    check("stale reason names the age and the limit",
          ("31 days" in f[0][1], "limit 30" in f[0][1]), (True, True))
    check("stale lead flags nothing", fl, [])

    not_benched = Lead(person=person("p-notbenched", bench=False,
                                     verified_from=(TODAY - timedelta(days=400)).isoformat()),
                       company=co)
    check("not benched, however old: the check never runs",
          judge_lead(not_benched, icp=_ICP, in_campaigns=set(), gates=gates), ([], []))

    no_bench_field = Lead(person=person("p-nobenchfield",
                                       verified_from=(TODAY - timedelta(days=400)).isoformat()),
                          company=co)
    check("bench field absent entirely: the check never runs",
          judge_lead(no_bench_field, icp=_ICP, in_campaigns=set(), gates=gates), ([], []))

    no_active_from = Lead(person=person("p-noactivefrom", bench=True), company=co)
    f, fl = judge_lead(no_active_from, icp=_ICP, in_campaigns=set(), gates=gates)
    check("benched, nothing to age: flags, does not fail",
          (f, [c for c, _ in fl]), ([], ["verification_age_unknown"]))

    # A caller's own `stale_days` override is honoured.
    lenient = Gates(today=TODAY, stale_days=60)
    f, _ = judge_lead(stale, icp=_ICP, in_campaigns=set(), gates=lenient)
    check("a wider stale_days window still passes at 31 days", f, [])


# ------------------------------------------------------------- hook approval

def test_judge_lead_hook_approval() -> None:
    gates = Gates(today=TODAY)

    no_hook_at_all = Lead(person=_person("p-nohook", hook=None), company=None, needs_hook=True)
    f, _ = judge_lead(no_hook_at_all, icp=_ICP, in_campaigns=set(), gates=gates)
    check("no hook at all: the OLD `hook` check fires, not hook_not_approved",
          [c for c, _ in f], ["hook"])

    unapproved = Lead(person=_person("p-unapproved"), company=None, needs_hook=True)
    f, _ = judge_lead(unapproved, icp=_ICP, in_campaigns=set(), gates=gates)
    check("has a hook, no hook_status at all: fails hook_not_approved",
          [c for c, _ in f], ["hook_not_approved"])
    check("reason names the actual value and cites decisions.md",
          ("None" in f[0][1], "decisions.md" in f[0][1]), (True, True))

    for status in ("draft", "rejected", "none"):
        lead = Lead(person=_person(f"p-{status}", hook_status=status), company=None,
                   needs_hook=True)
        f, _ = judge_lead(lead, icp=_ICP, in_campaigns=set(), gates=gates)
        check(f"hook_status={status!r} fails", [c for c, _ in f], ["hook_not_approved"])

    # A real company here (matching `_ICP`) so these two truly-clean cases
    # aren't muddied by the pre-existing `icp:new company` flag.
    co = _company("co-hookapproval")
    approved = Lead(person=_person("p-approved", company="co-hookapproval",
                                   hook_status=HOOK_APPROVED), company=co, needs_hook=True)
    check("hook_status=approved passes",
          judge_lead(approved, icp=_ICP, in_campaigns=set(), gates=gates), ([], []))

    not_needed = Lead(person=_person("p-notneeded", company="co-hookapproval"), company=co,
                      needs_hook=False)
    check("campaign copy doesn't use the hook: check never runs",
          judge_lead(not_needed, icp=_ICP, in_campaigns=set(), gates=gates), ([], []))


# -------------------------------------------------------- batch account cap

def test_judge_batch_account_cap_and_slice_collision() -> None:
    """`judge_batch`'s own same-run bookkeeping (2026-09-15, replacing the
    old `one_per_company` — one slot per company per run — with the account
    rule: up to `account_state.ACCOUNT_CAP` people per account per run,
    each a distinct slice). This is deliberately a DIFFERENT check from
    `judge_lead`'s `gate:account_cap`/`gate:slice_active`, which compare a
    single lead against CURRENTLY ACTIVE people from `Gates.account_views`
    — this one compares batch-mates against EACH OTHER and, when an account
    view is supplied, against that account's already-active headcount too.
    """
    co = _company("co-batchcap")

    def lead(rid, slice_, **kw):
        return Lead(person=_person(rid, email=f"{rid}@x.example", company="co-batchcap",
                                   slice=slice_, **kw), company=co)

    # 4 people, 4 distinct slices, no Gates at all: all four pass.
    four = [lead("p-1", "Ops/L2/sales"), lead("p-2", "Ops/L3/sales"),
           lead("p-3", "Ops/L4/sales"), lead("p-4", "Leasing/L2/sales")]
    v = judge_batch(four, icp=_ICP, membership={}, gates=None)
    check("4 distinct slices at one company all pass", v["failures"], [])

    # A 5th, still a distinct slice: held account_cap (4 already kept, no
    # room left), never slice_collision (nothing it collides with).
    five = four + [lead("p-5", "Leasing/L3/sales")]
    v = judge_batch(five, icp=_ICP, membership={}, gates=None)
    check("5th distinct-slice lead held account_cap",
          [(f["record_id"], f["code"]) for f in v["failures"]],
          [("p-5", "batch_account_cap")])
    check("account_cap names the cap", "4" in v["failures"][0]["reason"], True)

    # Two leads, the SAME slice: the second is held slice_collision, not
    # account_cap — there is room (only 1 kept), the slices just agree.
    pair = [lead("p-a", "Ops/L2/sales"), lead("p-b", "Ops/L2/sales")]
    v = judge_batch(pair, icp=_ICP, membership={}, gates=None)
    check("same slice: the second is held slice_collision",
          [(f["record_id"], f["code"]) for f in v["failures"]],
          [("p-b", "slice_collision")])
    check("slice_collision names the slice and the kept address",
          ("Ops/L2/sales" in v["failures"][0]["reason"],
           "p-a@x.example" in v["failures"][0]["reason"]), (True, True))

    # No slice on either side never collides — two unclassified people at
    # the same company both pass (there's room under the cap).
    unclassified = [lead("p-u1", None), lead("p-u2", None)]
    v = judge_batch(unclassified, icp=_ICP, membership={}, gates=None)
    check("two unset-slice leads never collide", v["failures"], [])

    # An account with 2 already active (Gates.account_views supplied):
    # admits 2 more distinct-slice leads, then holds the 3rd on account_cap.
    view2 = _account_view("In sequence", reason="2 active",
                          active_person_ids=("a1", "a2"))
    gates2 = Gates(today=TODAY, account_views={"co-batchcap": view2})
    three_more = [lead("p-6", "Ops/L2/sales"), lead("p-7", "Ops/L3/sales"),
                 lead("p-8", "Ops/L4/sales")]
    v = judge_batch(three_more, icp=_ICP, membership={}, gates=gates2)
    check("2 active + 2 new distinct slices: both admit, the 3rd is capped",
          [(f["record_id"], f["code"]) for f in v["failures"]],
          [("p-8", "batch_account_cap")])
    check("reason counts the already-active headcount",
          "2 already active" in v["failures"][0]["reason"], True)


# --------------------------------------------------------------- lead cap

def test_judge_batch_lead_cap() -> None:
    over = {"held": 24_800, "incoming": 300, "limit": WORKSPACE_LEAD_CAP,
           "free": 200, "would_be": 25_100, "over": True, "campaigns": 40}
    gates = Gates(today=TODAY, lead_cap=over)
    leads = [Lead(person=_person("p-a", email="a@x.example"), company=None),
            Lead(person=_person("p-b", email="b@x.example"), company=None)]
    v = judge_batch(leads, icp=_ICP, membership=None, gates=gates)
    check("every lead in the batch fails, lead_cap",
          sorted((f["record_id"], f["code"]) for f in v["failures"]),
          [("p-a", "lead_cap"), ("p-b", "lead_cap")])
    check("checked still counts the batch", v["checked"], 2)
    check("lead_cap surfaces on the output", v["lead_cap"], over)
    check("gates_checked is true", v["gates_checked"], True)
    reason = v["failures"][0]["reason"]
    check("reason names held, incoming, limit and free",
          all(s in reason for s in ("24800", "300", str(WORKSPACE_LEAD_CAP), "200")), True)

    under = {**over, "over": False}
    gates_ok = Gates(today=TODAY, lead_cap=under)
    v = judge_batch(leads, icp=_ICP, membership=None, gates=gates_ok)
    check("under cap: no lead_cap failures",
          [f for f in v["failures"] if f["code"] == "lead_cap"], [])

    check("no gates at all: lead_cap never fires",
          judge_batch(leads, icp=_ICP, membership=None)["failures"], [])


# ----------------------------------------------------------- catch-all cap

def test_judge_batch_catch_all_cap() -> None:
    """`catch_all_cap` fires now (WP6b review fix): `dispatch._email_ok`
    widened to accept Catch-all, matching
    `write.SENDABLE_VERIFICATION = {"Verified", "Catch-all"}` — the
    pre-existing "email" check no longer drops every Catch-all lead before
    the batch-level rules ever see it.

    The first Catch-all lead at a company passes every other check, so it
    claims BOTH `kept` (the account-cap slot — one of up to
    `account_state.ACCOUNT_CAP`, since 2026-09-15) and `catch_all_kept` (the
    Catch-all-specific one) — `kept` does not distinguish by verification
    quality. The second Catch-all lead at the same company has room under
    the account cap (only 1 of 4 kept, no slice set on either so no
    collision) and so fails ONLY `catch_all_cap` — the account-cap rule
    itself has nothing to say about it. Whether a company should be able to
    keep one Verified lead AND one Catch-all lead in the same run (two
    distinct slots, per this module's own `catch_all_kept` comment) is a
    separate, unresolved design question — untouched here since no confirmed
    finding asked for it.
    """
    co = _company("co-catchall")
    first = Lead(person=_person("p-ca-a", email="ca-a@x.example", verified="Catch-all",
                                company="co-catchall"), company=co)
    second = Lead(person=_person("p-ca-b", email="ca-b@x.example", verified="Catch-all",
                                 company="co-catchall"), company=co)
    v = judge_batch([first, second], icp=_ICP, membership={}, gates=None)

    def codes_for(rid: str) -> set[str]:
        return {f["code"] for f in v["failures"] if f["record_id"] == rid}

    check("the first Catch-all lead passes clean", codes_for("p-ca-a"), set())
    check("the second has room under the account cap, fails only catch_all_cap",
          codes_for("p-ca-b"), {"catch_all_cap"})
    check("catch_all_cap names the kept address",
          next(f["reason"] for f in v["failures"]
               if f["record_id"] == "p-ca-b" and f["code"] == "catch_all_cap"),
          "second Catch-all address at co-catchall this run (kept ca-a@x.example)")

    # The code IS wired the way the spec asks (readable directly in
    # `judge_batch`): a `catch_all_kept` dict, keyed by company, populated
    # under the identical "passes every other check, not blocked" gate
    # `kept` uses. Once a Catch-all lead can ever satisfy that gate, the
    # second-at-a-company case fires with no further change to this file.


# --------------------------------------------------------------- check_leads

def test_check_leads_builds_gates_and_fetches_cap() -> None:
    inst = _StubInstantly(analytics=[{"leads_count": 100}, {"leads_count": 50}])
    leads = [Lead(person=_person("p-1", email="p1@x.example"), company=None)]
    v = check_leads(inst, leads, icp=_ICP)
    check("no gates given: lead_cap auto-fetched", v["lead_cap"],
          {"held": 150, "incoming": 1, "limit": WORKSPACE_LEAD_CAP,
           "free": WORKSPACE_LEAD_CAP - 150, "would_be": 151, "over": False, "campaigns": 2,
           "source": "analytics"})
    check("gates_checked is true even when the caller gave none", v["gates_checked"], True)

    given_gates = Gates(today=TODAY, lead_cap={"held": 1, "incoming": 1, "limit": 25_000,
                                              "free": 24_999, "would_be": 2, "over": False,
                                              "campaigns": 1})
    v2 = check_leads(inst, leads, icp=_ICP, gates=given_gates)
    check("a caller-supplied lead_cap is never re-fetched", v2["lead_cap"], given_gates.lead_cap)

    check("empty batch: no leads to check, no crash",
          check_leads(inst, [], icp=_ICP)["checked"], 0)

    # A test double built before this fetcher existed (no campaign_analytics
    # at all) must never crash — it's treated as "cannot count", same as no key.
    old_stub = _StubInstantly(has_analytics=False)
    v3 = check_leads(old_stub, leads, icp=_ICP)
    check("client without campaign_analytics: lead_cap is None, no crash", v3["lead_cap"], None)


def test_check_leads_strict_no_key_fails_all() -> None:
    no_key = _StubInstantly(api_key=None)
    leads = [Lead(person=_person("p-1", email="p1@x.example"), company=None),
            Lead(person=_person("p-2", email="p2@x.example"), company=None)]

    v = check_leads(no_key, leads, icp=_ICP, strict=True)
    check("strict, no key: every lead fails lead_cap",
          sorted((f["record_id"], f["code"]) for f in v["failures"]),
          [("p-1", "lead_cap"), ("p-2", "lead_cap")])
    check("the reason names the missing key",
          "INSTANTLY_API_KEY not set" in v["failures"][0]["reason"], True)

    v2 = check_leads(no_key, leads, icp=_ICP, strict=False)
    check("dry run, no key: normal per-lead judging, no blanket failure",
          [f for f in v2["failures"] if f["code"] == "lead_cap"], [])


def test_check_leads_rebuild_preserves_caller_gates() -> None:
    """Latent defect found 2026-09-19: whenever the caller's `Gates` arrives
    with `lead_cap=None` (dispatch's own normal shape any time
    `fetch_lead_cap` could not verify a real ceiling up front — no
    analytics, no key, a transient read failure), `check_leads` used to
    REBUILD its own bare `Gates(...)` naming only some of the fields, so
    any field it forgot silently reset to its dataclass default and
    disarmed the gate that field feeds. It now uses `dataclasses.replace`,
    which carries every caller-supplied field forward and fills in only
    `lead_cap`.

    Proof: a LinkedIn lead with a non-US location (Ontario, CA) at an
    account the CALLER's `account_views` marks Blocked must be refused
    BOTH `recipient_country` (PRD §2.3/§7.5, the ONLY timezone refusal; a
    WPU9 gate that runs for every LinkedIn lead whenever `gates` is given)
    AND `account_blocked` (which can only fire if the caller's
    `account_views` survived the rebuild) — even though `check_leads` had
    to fetch `lead_cap` itself."""
    inst = _StubInstantly(analytics=[{"leads_count": 1}])
    co = _company("co-fx-provider-reset")
    lead = Lead(
        person=_person("p-fx-provider-reset", email=None, company="co-fx-provider-reset",
                       linkedin="https://www.linkedin.com/in/fx-reset",
                       location=("Ontario", "CA")),
        company=co, channel="LinkedIn")
    # `lead_cap=None`: the exact shape `check_leads`' own `gates.lead_cap is
    # None and provider.api_key` rebuild branch fires on.
    gates = Gates(today=TODAY, lead_cap=None, account_views={
        "co-fx-provider-reset": _account_view("Blocked", reason="account_status=Do Not Contact")})
    v = check_leads(inst, [lead], icp=_ICP, gates=gates)
    codes = {f["code"] for f in v["failures"] if f["record_id"] == "p-fx-provider-reset"}
    check("check_leads had to fetch lead_cap itself (proves the rebuild path ran)",
          v["lead_cap"] is not None, True)
    check("a CA-located LinkedIn lead must still be refused recipient_country "
          "after check_leads rebuilds Gates internally",
          "recipient_country" in codes, True)
    check("the caller's account_views survived the rebuild (the Blocked account "
          "still refuses the lead account_blocked)",
          "account_blocked" in codes, True)


# ----------------------------------------------------------------- fetchers

def test_fetch_account_views() -> None:
    co_a = _company("co-a")
    co_b = _company("co-b")
    person_a = _person("p-a", email="a@x.example", company="co-a")
    enr_a = {"id": {"record_id": "enr-a"}, "values": {
        "company": [{"target_record_id": "co-a"}],
        "person": [{"target_record_id": "p-a"}],
        "outcome": [{"option": {"title": "Active"}}],
        "last_contacted": [{"value": TODAY.isoformat()}]}}
    stub = _StubAttio(people=[person_a], enrollments=[enr_a])

    views = fetch_account_views(stub, {"co-a": co_a, "co-b": co_b}, today=TODAY)
    check("every requested company gets a view", sorted(views), ["co-a", "co-b"])
    check("co-a is In sequence (an active enrollment inside the reply window)",
          views["co-a"].state, "In sequence")
    check("co-b has no people or enrollments at all: Exhausted, not Available "
         "(a company record with 0 emailable is Exhausted; Available needs "
         "either some history or company=None — account_state.py's own rule)",
          views["co-b"].state, "Exhausted")
    check("two batched reads, not one per company", len(stub.calls), 2)
    check("both reads scoped to the batch's companies",
          {c[1]: sorted(c[2]) for c in stub.calls},
          {"company": ["co-a", "co-b"]})

    check("no companies: no reads at all, empty result",
          (fetch_account_views(stub, {}), len(stub.calls)), ({}, 2))


def test_fetch_lead_cap() -> None:
    inst = _StubInstantly(analytics=[{"leads_count": 24_000}, {"leads_count": 500},
                                     {"leads_count": None}])
    cap = fetch_lead_cap(inst, incoming=600)
    check("sums leads_count, treats None as 0",
          cap, {"held": 24_500, "incoming": 600, "limit": WORKSPACE_LEAD_CAP,
               "free": 500, "would_be": 25_100, "over": True, "campaigns": 3,
               "source": "analytics"})

    small = fetch_lead_cap(inst, incoming=10, limit=100)
    check("a caller-given limit is honoured, free floors at 0",
          (small["limit"], small["free"], small["over"]), (100, 0, True))

    check("no api key: None", fetch_lead_cap(_StubInstantly(api_key=None), incoming=1), None)
    check("no campaign_analytics at all: None, no crash",
          fetch_lead_cap(_StubInstantly(has_analytics=False), incoming=1), None)


def test_fleet_capacity() -> None:
    check("accounts could not be fetched at all", fleet_capacity(None),
          {"checked": False, "inboxes": 0, "healthy": 0, "paused": 0,
           "errored": 0, "daily_send_capacity": 0, "all_healthy_capacity": 0,
           "healthy_in_live_campaigns": 0})

    accounts = {
        "a@x.com": {"status": 3, "daily_limit": 20},     # healthy SMTP box
        "b@x.com": {"status": 1, "daily_limit": 30},     # also healthy per HEALTHY_ACCOUNT_STATUS
        "c@x.com": {"status": 2, "daily_limit": 20},     # paused
        "d@x.com": {"status": -1, "daily_limit": 20},    # errored (OAuth failure)
        "e@x.com": {"status": 3},                        # healthy, no daily_limit on the record
    }
    cap = fleet_capacity(accounts)
    check("fleet capacity tallies each bucket; live senders unknown, so no live capacity",
          cap, {"checked": True, "inboxes": 5, "healthy": 3, "paused": 1, "errored": 1,
               "daily_send_capacity": None, "all_healthy_capacity": 50,
               "healthy_in_live_campaigns": None})
    check("HEALTHY_ACCOUNT_STATUS is (1, 3) per CLAUDE.md", HEALTHY_ACCOUNT_STATUS, (1, 3))

    # 2026-10-12: capacity counts only healthy mailboxes on a live campaign.
    # b@ (healthy, 30/day) is attached to no live campaign; c@ is live but
    # paused. Only a@ (20/day) and e@ (no limit) count.
    cap = fleet_capacity(accounts, {"A@x.com", "c@x.com", "e@x.com"})
    check("daily_send_capacity counts healthy mailboxes on a live campaign only",
          (cap["daily_send_capacity"], cap["healthy_in_live_campaigns"],
           cap["all_healthy_capacity"]), (20, 2, 50))
    check("no live campaign at all: zero capacity, full sum kept",
          (fleet_capacity(accounts, set())["daily_send_capacity"],
           fleet_capacity(accounts, set())["all_healthy_capacity"]), (0, 50))


def test_fetch_live_senders() -> None:
    """The senders of every ACTIVE campaign, read from `campaign(cid)` when
    the list row carries none (Smartlead's list never does). A provider that
    cannot list campaigns gives None, never an exception."""
    class _Provider:
        def __init__(self):
            self.asked: list[str] = []

        def campaigns(self):
            return [PCampaign(id="1", status="active"),
                    PCampaign(id="2", status="paused", senders=("paused@x.com",)),
                    PCampaign(id="3", status="active", senders=("Listed@x.com",)),
                    PCampaign(id="4", status="draft")]

        def campaign(self, cid):
            self.asked.append(cid)
            return PCampaign(id=cid, status="active", senders=("a@x.com", "b@x.com"))

    provider = _Provider()
    check("live senders: active campaigns only, lowercased",
          fetch_live_senders(provider), {"a@x.com", "b@x.com", "listed@x.com"})
    check("live senders: only the active campaign with no listed senders is read",
          provider.asked, ["1"])

    class _NoList:
        pass
    check("live senders: unreadable is None", fetch_live_senders(_NoList()), None)


def test_report_capacity_and_lead_cap() -> None:
    capacity = {"checked": True, "inboxes": 5, "healthy": 3, "paused": 1, "errored": 1,
               "daily_send_capacity": 50}
    clean_campaigns = {"cid-a": {"ok": True, "failures": []}}
    clean_leads = {"checked": 0, "failures": [], "flags": [], "membership_checked": False,
                  "lead_cap": {"over": False}, "gates_checked": True}

    rep = preflight_report(clean_campaigns, clean_leads, capacity=capacity)
    check("capacity rides along on the report", rep["capacity"], capacity)
    check("lead_cap is surfaced at the top level too", rep["lead_cap"], clean_leads["lead_cap"])
    check("ok stays true: capacity never gates anything", rep["ok"], True)

    errored_capacity = {**capacity, "errored": 5, "healthy": 0}
    rep2 = preflight_report(clean_campaigns, clean_leads, capacity=errored_capacity)
    check("even a fully-errored fleet leaves ok untouched", rep2["ok"], True)

    rep3 = preflight_report(clean_campaigns, None)
    check("no leads given: capacity defaults to None, lead_cap to None",
          (rep3["capacity"], rep3["lead_cap"]), (None, None))


# ------------------------------------------------------- code map consistency

def test_reasons_code_maps_cover_every_bare_code() -> None:
    """A guard against `preflight.py` and `reasons.py` drifting apart: every
    bare code either module can produce must be a key in `PREFLIGHT_CODE`,
    and every state `ACCOUNT_STATE_TO_GATE_CODE` can return must itself be a
    `PREFLIGHT_CODE` key. 16, not 15, since 2026-09-15: `one_per_company`
    (one bare code) was replaced by `slice_collision` and
    `batch_account_cap` (two), `judge_batch`'s own same-run bookkeeping for
    the account-cap rule (`account_state.ACCOUNT_CAP` people per account,
    distinct slices) — `batch_account_cap` is deliberately its own bare code,
    not the pre-existing `account_cap` (which is `judge_lead`'s gate check
    against currently ACTIVE people, a different question)."""
    # 20, not 16, since 2026-09-16 (WPL2): four LinkedIn codes
    # inserted — `do_not_contact`, `no_profile_url`, `no_seat`,
    # `sequence_missing` — the existing 16 in their original relative order.
    # 25, not 20, since 2026-09-19 (WPU9): five more — `recipient_country`
    # and `seat_cannot_pace` (this package's own) plus the three render
    # stops folded from `render_linkedin.RENDER_STOPS`
    # (`missing_variable`, `unrendered_variable`, `note_too_long`), again
    # with every pre-existing relative order untouched.
    #
    # THE BARE NUMBER IS DELIBERATELY GONE. A hard-coded count is what
    # broke this test on both folds while saying nothing about WHICH code
    # drifted, and it could never catch the real failure mode — a code
    # added to `REASONS['preflight']` with no precedence slot at all, which
    # `_resolve`/`dispatch.execute` then sort to the very END of the list
    # (`precedence.get(code, len(PREFLIGHT_PRECEDENCE))`) and silently let
    # every other failure outrank. What is locked down instead is the
    # BIJECTION between the closed vocabulary and the precedence list, in
    # both directions, so the next fold either lands in both files or the
    # failure names exactly what it missed.
    #
    # The ONE documented asymmetry: `preflight:in_instantly` is retained in
    # the closed vocabulary only so historical run reports (written before
    # WP15's provider-neutral rename) still parse, and nothing emits it any
    # more — so it has no bare code and no precedence slot, by design. Same
    # carve-out `test_gate_fixture_all_codes_reachable` makes for its lack
    # of a fixture row.
    legacy_unemitted = {"preflight:in_instantly"}
    resolved = [PREFLIGHT_CODE.get(bare) or f"preflight:{bare}"
                for bare in PREFLIGHT_PRECEDENCE]
    check("no bare code appears twice in PREFLIGHT_PRECEDENCE",
          len(set(PREFLIGHT_PRECEDENCE)), len(PREFLIGHT_PRECEDENCE))
    check("no two precedence slots resolve to the same ledger code",
          len(set(resolved)), len(resolved))
    check("every precedence code resolves to a code in REASONS['preflight']",
          sorted(set(resolved) - REASONS["preflight"]), [])
    check("every closed preflight code has a precedence slot, except the "
          "legacy never-emitted preflight:in_instantly",
          sorted(REASONS["preflight"] - set(resolved)), sorted(legacy_unemitted))
    # The count, derived rather than typed: one slot per emittable code,
    # no more and no fewer. Self-updating on the next fold precisely
    # because it is not a magic number.
    check("PREFLIGHT_PRECEDENCE has exactly one slot per emittable code",
          len(PREFLIGHT_PRECEDENCE),
          len(REASONS["preflight"]) - len(legacy_unemitted))
    check("every precedence code is a PREFLIGHT_CODE key",
          set(PREFLIGHT_PRECEDENCE) <= set(PREFLIGHT_CODE), True)
    check("every PREFLIGHT_CODE value is a real preflight reasons.py code",
          set(PREFLIGHT_CODE.values()) <= REASONS["preflight"], True)
    check("every PREFLIGHT_FLAG_CODE value is a real preflight flag code",
          set(PREFLIGHT_FLAG_CODE.values()) <= FLAGS["preflight"], True)
    # The reverse containment, same reasoning as the stop codes above: a
    # flag added to `FLAGS['preflight']` with no bare-code route into it is
    # a flag `judge_lead` can never raise. `preflight:draft_needs_
    # activation` is the one deliberate exception — `judge_campaign` writes
    # it directly as a FULL code onto a campaign's own `flags`, never
    # through `judge_lead`'s bare-code path (see
    # `test_draft_campaign_flagged_not_failed`).
    campaign_only_flags = {"preflight:draft_needs_activation"}
    check("every preflight flag is reachable through PREFLIGHT_FLAG_CODE, "
          "except the campaign-level draft flag",
          sorted(FLAGS["preflight"] - set(PREFLIGHT_FLAG_CODE.values())),
          sorted(campaign_only_flags))
    check("every ACCOUNT_STATE_TO_GATE_CODE value is a PREFLIGHT_CODE key",
          set(ACCOUNT_STATE_TO_GATE_CODE.values()) <= set(PREFLIGHT_CODE), True)
    # Deliberately only the three freezing states — In sequence, Exhausted
    # and Available all pass the gate (see the module docstring).
    check("only Blocked/Engaged/Cooling map to a gate code",
          set(ACCOUNT_STATE_TO_GATE_CODE), {"Blocked", "Engaged", "Cooling"})


# ----------------------------------------------------------- precedence

def _winner(failures: list[tuple[str, str]]) -> tuple[str, str]:
    """The same walk `dispatch.execute`/`_resolve` do: sort by
    `PREFLIGHT_PRECEDENCE`, the first is the code that wins (with the rest
    folded into its detail), never a second stop for the same row."""
    precedence = {code: i for i, code in enumerate(PREFLIGHT_PRECEDENCE)}
    ordered = sorted(failures, key=lambda f: precedence.get(f[0], len(PREFLIGHT_PRECEDENCE)))
    first, rest = ordered[0], [c for c, _ in ordered[1:]]
    detail = first[1]
    if rest:
        detail += "; also failed: " + ", ".join(rest)
    return PREFLIGHT_CODE.get(first[0]) or f"preflight:{first[0]}", detail


def test_precedence_multi_code() -> None:
    """WP6b widens `PREFLIGHT_PRECEDENCE` from 6 codes to 15; this locks the
    ordering down at both ends of the new range, not just the pre-existing
    first_name/hook case `test_ingest.test_preflight_multi_code_precedence`
    already covers."""
    # `gate:lead_cap` is a whole-BATCH refusal (`judge_batch` returns before
    # any per-lead check runs once `gates.lead_cap["over"]` is true — see
    # `test_judge_batch_lead_cap`), so a real lead can never carry lead_cap
    # AND email AND hook_not_approved out of one `judge_lead`/`judge_batch`
    # call. What's under test here is the SORT ITSELF — `_winner`, the exact
    # walk `dispatch.execute` does over whatever failures a row carries —
    # proving lead_cap wins over both even when a row is (hypothetically,
    # or via some future check ordering) carrying all three, exactly as
    # PREFLIGHT_PRECEDENCE's own comment promises ("first ... so a refused
    # batch reads as one story").
    code, detail = _winner([
        ("hook_not_approved", "hook_status is 'draft', must be 'approved'"),
        ("lead_cap", "batch refused: 24990 leads held + 20 incoming would exceed 25000"),
        ("email", "email_verification is Risky, not Verified"),
    ])
    check("lead_cap wins over email and hook_not_approved", code, "gate:lead_cap")
    check("the detail names both runners-up, in precedence order",
          detail, "batch refused: 24990 leads held + 20 incoming would exceed 25000"
                  "; also failed: email, hook_not_approved")

    # account_cooling vs icp CAN genuinely co-occur through one real
    # `judge_lead` call (no short-circuit involved): a Cooling account whose
    # company is also off-ICP.
    co = _company("co-cooling-icp", niche="Solar")          # off-ICP: wrong niche
    gates = Gates(today=TODAY, account_views={
        "co-cooling-icp": _account_view("Cooling", reason="sequence ended 2026-09-01",
                                        next_sweep=date(2026, 9, 29))})
    lead = Lead(person=_person("p-cooling-icp", email="ci@x.example", company="co-cooling-icp"),
               company=co)
    failures, _flags = judge_lead(lead, icp=_ICP, in_campaigns=set(), gates=gates)
    codes = {c for c, _ in failures}
    check("this lead genuinely fails both account_cooling and icp",
          {"account_cooling", "icp"} <= codes, True)
    code2, _detail2 = _winner(failures)
    check("account_cooling wins over icp", code2, "gate:account_cooling")


# --------------------------------------------------------- the gate fixture

def _resolve(stage, rid: str, verdict: dict) -> None:
    """One row's fate on the `preflight` ledger stage, the exact walk
    `dispatch.execute` does: sort this record's failures by
    `PREFLIGHT_PRECEDENCE`, stop under the first (bare-code -> ledger-code
    via `PREFLIGHT_CODE`), or pass it on when there are none."""
    precedence = {code: i for i, code in enumerate(PREFLIGHT_PRECEDENCE)}
    fails = [f for f in verdict["failures"] if f["record_id"] == rid]
    if not fails:
        stage.pass_on(rid)
        return
    fails = sorted(fails, key=lambda f: precedence.get(f["code"], len(PREFLIGHT_PRECEDENCE)))
    first, rest = fails[0], [f["code"] for f in fails[1:]]
    detail = first["reason"]
    if rest:
        detail += "; also failed: " + ", ".join(rest)
    code = PREFLIGHT_CODE.get(first["code"]) or f"preflight:{first['code']}"
    stage.stop(rid, code, detail)


def _render_spec(*bodies: str):
    """A render spec for `judge_lead`'s WPU9 render gate, built exactly the
    way `dispatch.py`'s own leads loop builds one — `preflight.spec_from_
    campaign_steps` over a judged campaign's `steps` — rather than a
    hand-rolled stand-in, so a fixture row proves the real production
    adapter reaches `render_linkedin.render_campaign`.

    Body 0 is the invitation note (the only step with a length gate);
    bodies 1..n are the m1/m2/m3 messages.
    """
    return spec_from_campaign_steps([{"variants": [{"body": b}]} for b in bodies])


def _build_gate_fixture() -> tuple[Ledger, dict]:
    """One `preflight` ledger stage producing every EMITTABLE closed
    `preflight`/`gate:*` code at least once (sixteen at WP6b, twenty at
    WPL2, twenty-five since WPU9 — the count is never typed here, it is
    whatever `REASONS['preflight']` holds minus the one legacy code
    `preflight:in_instantly`, which nothing emits) — the WP6b half of
    `test_ledger_dispatch_stations`'s "every reachable reason has a
    fixture" walk, done here with hand-built `Lead`s and `Gates` so it
    needs no Dispatcher, no fake Instantly/Attio HTTP surface.

    FOUR separate `judge_batch` calls feed the one ledger stage, because
    the workspace lead-cap guard refuses a WHOLE batch — it cannot share a
    call with rows meant to pass or fail some other way — the account
    state / stale verification / hook approval / catch-all rows need their
    own `Gates` (account_views, bench dates) that would be noise on the
    same-run-only codes' rows, and WPU9's five codes need a fourth `Gates`
    again (any `Gates` given arms the country / no-brace / note-length
    gates for a LinkedIn lead) with `account_views` left unfetched so no
    account-state code can outrank the one code each of those rows exists
    to prove.

    Returns (ledger, notes) — `notes` documents the one code
    (`catch_all_cap`) that fires correctly but never wins ledger precedence
    over the pre-existing `email` check (see this unit's final report).
    """
    led = Ledger("ingest", vocabulary=REASONS, flag_vocabulary=FLAGS)
    stage = led.stage("preflight", input="route")

    # ---- batch 1: the same-run-only codes, gates=None (they don't need any) ----
    # (`preflight:email/first_name/in_campaign/icp/hook`, plus the two
    # 2026-09-15 account-rule codes below, `preflight:account_cap` and
    # `preflight:slice_collision` — `judge_batch`'s own bookkeeping, counted
    # purely within this run since no `Gates.account_views` is given.)
    email_lead = Lead(person=_person("p-fx-email", email=None), company=None)
    firstname_lead = Lead(person=_person("p-fx-firstname", first="Mitch Walters"), company=None)
    # `preflight:no_first_name` (2026-10-12): a lone initial, nothing to greet.
    nofirstname_lead = Lead(person=_person("p-fx-nofirstname", first="J", last="Smith",
                                           email="fx-j@x.example"), company=None)
    # WP15: the code emitted here is `preflight:in_campaign` (provider-
    # neutral — a judge never names a vendor); `preflight:in_instantly` is
    # retained in the closed vocabulary only so historical reports still
    # parse and is deliberately never emitted, so it has no fixture row.
    in_instantly_lead = Lead(person=_person("p-fx-ininstantly", email="fx-inst@x.example"),
                             company=None)
    icp_co = _company("co-fx-icp", niche="Solar")
    icp_lead = Lead(person=_person("p-fx-icp", email="fx-icp@x.example", company="co-fx-icp"),
                    company=icp_co)
    hook_co = _company("co-fx-hook")
    hook_lead = Lead(person=_person("p-fx-hook", email="fx-hook@x.example",
                                    company="co-fx-hook", hook=None),
                     company=hook_co, needs_hook=True)
    # `preflight:account_cap` — `judge_batch`'s own same-run bookkeeping,
    # replacing the old `one_per_company` (one slot) with the account rule
    # (up to `account_state.ACCOUNT_CAP`, 4, per company per run). Five
    # leads, distinct slices, gates=None (so the cap counts purely within
    # this run) — the first four admit, the fifth is the one that hits it.
    cap_co = _company("co-fx-batchcap")
    batchcap_leads = [
        Lead(person=_person(f"p-fx-batchcap-{i}", email=f"fx-batchcap-{i}@x.example",
                            company="co-fx-batchcap", slice=s), company=cap_co)
        for i, s in enumerate(("Ops/L2/sales", "Ops/L3/sales", "Ops/L4/sales",
                               "Leasing/L2/sales", "Leasing/L3/sales"))
    ]
    # `preflight:slice_collision` — two leads at one company in the same run
    # whose slices collide (`account_state.slices_collide`); the second is
    # the one held.
    coll_co = _company("co-fx-slicecoll")
    coll_first = Lead(person=_person("p-fx-coll-a", email="fx-coll-a@x.example",
                                     company="co-fx-slicecoll", slice="Ops/L2/sales"),
                      company=coll_co)
    coll_second = Lead(person=_person("p-fx-coll-b", email="fx-coll-b@x.example",
                                      company="co-fx-slicecoll", slice="Ops/L2/sales"),
                       company=coll_co)

    # WPL2 (2026-09-16): the four LinkedIn codes, each its own
    # same-run-only row, gates=None (none of the four needs one).
    # `preflight:do_not_contact` — fires on BOTH channels; an Email lead is
    # enough to prove it (a LinkedIn-only fixture would leave the
    # Email-side branch of `judge_lead`'s check unexercised).
    dnc_lead = Lead(person=_person("p-fx-dnc", email="fx-dnc@x.example",
                                   do_not_contact=True), company=None)
    # `preflight:no_profile_url` — a LinkedIn lead with no `linkedin` value.
    no_profile_lead = Lead(person=_person("p-fx-noprofile", email=None),
                           company=None, channel="LinkedIn")
    # `preflight:no_seat` / `preflight:sequence_missing` — campaign-level
    # blocking codes carried onto an otherwise-clean LinkedIn lead via
    # `Lead.campaign_codes`, exactly how `dispatch.py` is designed to wire
    # `judge_campaign`'s own `blocking_codes` onto the people it held.
    no_seat_lead = Lead(person=_person("p-fx-noseat", email=None,
                                       linkedin="https://www.linkedin.com/in/noseat"),
                        company=None, channel="LinkedIn", campaign_codes=("no_seat",))
    seq_missing_lead = Lead(
        person=_person("p-fx-seqmissing", email=None,
                       linkedin="https://www.linkedin.com/in/seqmissing"),
        company=None, channel="LinkedIn", campaign_codes=("sequence_missing",))

    batch1 = [email_lead, firstname_lead, nofirstname_lead, in_instantly_lead, icp_lead, hook_lead,
             *batchcap_leads, coll_first, coll_second,
             dnc_lead, no_profile_lead, no_seat_lead, seq_missing_lead]
    stage.arrive([l.record_id for l in batch1])
    membership = {"fx-inst@x.example": {"cid-other"}}
    verdict1 = judge_batch(batch1, icp=_ICP, membership=membership, gates=None)
    for lead in batch1:
        _resolve(stage, lead.record_id, verdict1)

    # ---- batch 2: the account-state / stale / hook-review / catch-all codes ----
    co_blocked = _company("co-fx-blocked")
    co_engaged = _company("co-fx-engaged")
    co_cooling = _company("co-fx-cooling")
    co_stale = _company("co-fx-stale")
    co_hna = _company("co-fx-hna")
    co_catchall = _company("co-fx-catchall")
    co_cap = _company("co-fx-cap")
    co_slice = _company("co-fx-slice")

    account_views = {
        "co-fx-blocked": _account_view("Blocked", reason="account_status=Do Not Contact"),
        "co-fx-engaged": _account_view("Engaged", reason="interest_status=Interested"),
        "co-fx-cooling": _account_view(
            "Cooling", reason="sequence ended 2026-09-01, cooldown to 2026-09-20",
            next_sweep=date(2026, 9, 20)),
        # These three don't need a fixture — flat "Available" keeps them from
        # generating a spurious `account_unknown` flag alongside their own
        # target code.
        "co-fx-stale": _account_view("Available"),
        "co-fx-hna": _account_view("Available"),
        "co-fx-catchall": _account_view("Available"),
        # Review fix (2026-09-15): 'In sequence' with the fourth slot taken,
        # and 'In sequence' with the incoming lead's own slice already
        # active — the two codes an account that already has room-for-more
        # people could never previously fail on.
        "co-fx-cap": _account_view("In sequence", reason="4 active",
                                   active_person_ids=("a1", "a2", "a3", "a4")),
        "co-fx-slice": _account_view("In sequence", reason="1 active",
                                     active_person_ids=("a1",),
                                     active_slices=("Leasing/L2/sales",)),
    }

    ab_lead = Lead(person=_person("p-fx-blocked", email="fx-blocked@x.example",
                                  company="co-fx-blocked"), company=co_blocked)
    ae_lead = Lead(person=_person("p-fx-engaged", email="fx-engaged@x.example",
                                  company="co-fx-engaged"), company=co_engaged)
    ac_lead = Lead(person=_person("p-fx-cooling", email="fx-cooling@x.example",
                                  company="co-fx-cooling"), company=co_cooling)
    stale_lead = Lead(
        person=_person("p-fx-stale", email="fx-stale@x.example", company="co-fx-stale",
                       bench=True, verified_from=(TODAY - timedelta(days=45)).isoformat()),
        company=co_stale)
    hna_lead = Lead(
        person=_person("p-fx-hna", email="fx-hna@x.example", company="co-fx-hna",
                       hook="great episode", hook_status="draft"),
        company=co_hna, needs_hook=True)
    # Two Catch-all leads at the same company — the scenario `catch_all_cap`
    # is written for. The first keeps the slot; the second is the row that
    # produces catch_all_cap (see test_judge_batch_catch_all_cap).
    ca_first = Lead(person=_person("p-fx-ca-a", email="fx-ca-a@x.example", verified="Catch-all",
                                   company="co-fx-catchall"), company=co_catchall)
    ca_second = Lead(person=_person("p-fx-ca-b", email="fx-ca-b@x.example", verified="Catch-all",
                                    company="co-fx-catchall"), company=co_catchall)
    cap_lead_5th = Lead(person=_person("p-fx-acctcap", email="fx-acctcap@x.example",
                                       company="co-fx-cap"), company=co_cap)
    slice_lead = Lead(person=_person("p-fx-slice", email="fx-slice@x.example",
                                     company="co-fx-slice", slice="Leasing/L2/sales"),
                      company=co_slice)

    batch2 = [ab_lead, ae_lead, ac_lead, stale_lead, hna_lead, ca_first, ca_second,
             cap_lead_5th, slice_lead]
    stage.arrive([l.record_id for l in batch2])
    gates2 = Gates(today=TODAY, account_views=account_views)
    verdict2 = judge_batch(batch2, icp=_ICP, membership=None, gates=gates2)
    for lead in batch2:
        _resolve(stage, lead.record_id, verdict2)

    # ---- batch 3: the workspace lead cap, alone (refuses the whole batch) ----
    cap_lead = Lead(person=_person("p-fx-cap", email="fx-cap@x.example"), company=None)
    stage.arrive([cap_lead.record_id])
    gates3 = Gates(today=TODAY, lead_cap={"held": 24_999, "incoming": 5, "limit": 25_000,
                                          "free": 1, "would_be": 25_004, "over": True,
                                          "campaigns": 12})
    verdict3 = judge_batch([cap_lead], icp=_ICP, membership=None, gates=gates3)
    _resolve(stage, cap_lead.record_id, verdict3)

    # ---- batch 4 (WPU9): the five codes folded in on 2026-09-19 ----
    # Every row here is a LinkedIn lead judged WITH a `Gates` (below) —
    # that is what arms the country / no-brace / note-length gates; with
    # `gates=None` `judge_lead` reproduces pre-WPU9 behaviour exactly (THE
    # NON-BREAKING RULE) and none of these three gates would run at all.
    # `account_views` is deliberately left unfetched (None) so no
    # account-state code can outrank the one code a row is built to prove,
    # and every lead sits at its OWN company so `judge_batch`'s
    # per-(company, channel) cap never fires either.
    #
    # Each of the five is the row's ONLY failure, on purpose: that is what
    # makes `test_gate_fixture_all_codes_reachable`'s "lands exactly once"
    # assertion proof that the code both FIRES and WINS precedence, rather
    # than merely existing in the closed list.
    li_url = "https://www.linkedin.com/in/fx"
    co_missingvar = _company("co-fx-missingvar")
    co_unrendered = _company("co-fx-unrendered")
    co_notelong = _company("co-fx-notelong")
    co_country = _company("co-fx-country")
    co_seatpace = _company("co-fx-seatpace")

    # `preflight:missing_variable` — render_linkedin rule 2/4: the campaign
    # carries no `sender_first_name`, so every message's sign-off has
    # nothing to fill. The lead itself is otherwise perfectly sendable;
    # the template variable is what is missing.
    missingvar_lead = Lead(
        person=_person("p-fx-missingvar", email=None, company="co-fx-missingvar",
                       linkedin=li_url),
        company=co_missingvar, channel="LinkedIn",
        render_candidates=(("cid-missingvar",
                            _render_spec("hi {{first_name}}, quick one",
                                         "more soon\n\n- {{sender_first_name}}"),
                            "li/sales/L3/Ops/note", None),))
    # `preflight:unrendered_variable` — render_linkedin rule 3, the
    # no-brace gate: a token the render values have no entry for, so
    # `render_text` refuses rather than shipping a literal `{{...}}` into
    # someone's LinkedIn inbox.
    unrendered_lead = Lead(
        person=_person("p-fx-unrendered", email=None, company="co-fx-unrendered",
                       linkedin=li_url),
        company=co_unrendered, channel="LinkedIn",
        render_candidates=(("cid-unrendered",
                            _render_spec("hi {{first_name}}, saw {{mystery_token}}"
                                         "\n\n- {{sender_first_name}}"),
                            "li/sales/L3/Ops/note", "Luka"),))
    # `preflight:note_too_long` — render_linkedin rule 6, the PRE-FLIGHT
    # half of the two-point length check (`NOTE_MAX_OURS`, 280, the binding
    # gate). Only the invitation note (step index 0) is measured; the
    # message bodies below it are not.
    notelong_lead = Lead(
        person=_person("p-fx-notelong", email=None, company="co-fx-notelong",
                       linkedin=li_url),
        company=co_notelong, channel="LinkedIn",
        render_candidates=(("cid-notelong",
                            _render_spec("hi {{first_name}}, " + ("context " * 40)
                                         + "- {{sender_first_name}}"),
                            "li/sales/L3/Ops/note", "Luka"),))
    # `preflight:recipient_country` — PRD §2.3/§7.5, the ONLY timezone
    # refusal. A missing or unmappable US STATE defaults and passes (the
    # `preflight:recipient_tz_default` flag, which every other row in this
    # batch raises); a non-US COUNTRY on file has no default the
    # feasibility proof covers, so it refuses outright.
    country_lead = Lead(
        person=_person("p-fx-country", email=None, company="co-fx-country",
                       linkedin=li_url, location=("Ontario", "CA")),
        company=co_country, channel="LinkedIn",
        render_candidates=(("cid-country",
                            _render_spec("hi {{first_name}}, quick one"
                                         "\n\n- {{sender_first_name}}"),
                            "li/sales/L3/Ops/note", "Luka"),))
    # `preflight:seat_cannot_pace` — a CAMPAIGN-level blocking fact carried
    # onto the lead via `Lead.campaign_codes`, exactly as `no_seat` and
    # `sequence_missing` already are (batch 1): the governor's own peek
    # says the seat cannot possibly pace another send today, so the person
    # is NAMED here instead of dying anonymously at `route`.
    seatpace_lead = Lead(
        person=_person("p-fx-seatpace", email=None, company="co-fx-seatpace",
                       linkedin=li_url),
        company=co_seatpace, channel="LinkedIn",
        campaign_codes=("seat_cannot_pace",))

    batch4 = [missingvar_lead, unrendered_lead, notelong_lead, country_lead,
              seatpace_lead]
    stage.arrive([l.record_id for l in batch4])
    gates4 = Gates(today=TODAY)
    verdict4 = judge_batch(batch4, icp=_ICP, membership=None, gates=gates4)
    for lead in batch4:
        _resolve(stage, lead.record_id, verdict4)

    notes = {
        "catch_all_cap": (
            "gate:catch_all_cap now has a row (WP6b review fix): "
            "p-fx-ca-a keeps the company's Catch-all slot, p-fx-ca-b fails "
            "catch_all_cap alone (2026-09-15: room under the account cap no "
            "longer blocks it the way one_per_company used to). See "
            "test_judge_batch_catch_all_cap for the full account."
        ),
        "preflight:account_cap": (
            "preflight:account_cap (2026-09-15, replacing one_per_company): "
            "judge_batch's own same-run bookkeeping, up to "
            "account_state.ACCOUNT_CAP distinct-slice people per company. "
            "p-fx-batchcap-4 is the 5th at co-fx-batchcap."
        ),
        "preflight:slice_collision": (
            "preflight:slice_collision (2026-09-15): two leads at "
            "co-fx-slicecoll in the same run share a slice; p-fx-coll-b is "
            "the second."
        ),
        "account_cap": (
            "gate:account_cap (review fix, 2026-09-15): an 'In sequence' "
            "account at the 4-person cap used to pass judge_lead with no "
            "further check. p-fx-acctcap is the 5th person at co-fx-cap."
        ),
        "slice_active": (
            "gate:slice_active (review fix, 2026-09-15): p-fx-slice's own "
            "slice collides with the one active person already at "
            "co-fx-slice."
        ),
        "preflight:missing_variable": (
            "WPU9 (2026-09-19), folded from render_linkedin.RENDER_STOPS: "
            "p-fx-missingvar's campaign carries no sender_first_name, so "
            "render_campaign's rule-2/4 gate excludes the person before "
            "enrollment. Batch 4 — LinkedIn leads judged with a Gates."
        ),
        "preflight:unrendered_variable": (
            "WPU9: the no-brace gate (render_linkedin rule 3). "
            "p-fx-unrendered's copy references {{mystery_token}}, which no "
            "render value fills, so render_text refuses rather than ship a "
            "literal brace into a LinkedIn inbox."
        ),
        "preflight:note_too_long": (
            "WPU9: render_linkedin rule 6, the pre-flight half of the "
            "two-point length check (NOTE_MAX_OURS 280, the binding one). "
            "p-fx-notelong's invitation note renders past it; message "
            "bodies are never length-gated."
        ),
        "preflight:recipient_country": (
            "WPU9 (PRD §2.3/§7.5): the ONLY timezone refusal. "
            "p-fx-country's primary_location carries country_code CA, "
            "which has no default the feasibility proof covers. A missing "
            "or unmappable US STATE defaults and passes instead — the "
            "preflight:recipient_tz_default flag every other batch-4 row "
            "raises."
        ),
        "preflight:seat_cannot_pace": (
            "WPU9: a CAMPAIGN-level blocking fact carried onto the lead via "
            "Lead.campaign_codes, same precedent as no_seat and "
            "sequence_missing — p-fx-seatpace is named at preflight rather "
            "than dying anonymously at route."
        ),
    }
    return led, notes


def test_gate_fixture_all_codes_reachable() -> None:
    led, _ = _build_gate_fixture()
    check("ledger balances", led.balanced(), True)
    stage = next(s for s in led.to_dict() if s["name"] == "preflight")

    by_reason: dict[str, list[str]] = {}
    for row in stage["stopped"]:
        by_reason.setdefault(row["reason"], []).append(row["id"])

    # gate:catch_all_cap is reachable now (WP6b review fix: `dispatch.
    # _email_ok` accepts Catch-all) — every closed preflight code gets a
    # primary row except preflight:email, which still lands on more than
    # one id (checked separately below). `preflight:in_instantly` is
    # excluded too: it is retained in the closed vocabulary only so
    # historical reports (written before the WP15 rename) still parse, and
    # `judge_lead` deliberately never emits it any more, so it can have no
    # fixture row.
    expected_primary = (
        set(REASONS["preflight"]) - {"preflight:email", "preflight:in_instantly"})
    check("every reachable code gets its own primary row",
          set(by_reason) - {"preflight:email"}, expected_primary)
    for reason, ids in by_reason.items():
        if reason == "preflight:email":
            continue
        check(f"{reason} lands exactly once", len(ids), 1)
    check("preflight:email lands on exactly p-fx-email — the Catch-all "
          "leads now pass that check",
          by_reason["preflight:email"], ["p-fx-email"])
    check("catch_all_cap lands on the second Catch-all lead",
          by_reason["gate:catch_all_cap"], ["p-fx-ca-b"])
    all_stopped_ids = {row["id"] for row in stage["stopped"]}
    check("the first Catch-all lead is not stopped under any code — it "
          "passed preflight clean",
          "p-fx-ca-a" in all_stopped_ids, False)



def test_placeholder_copy_fails_the_campaign() -> None:
    """A content campaign cloned by campaign_reconcile carries COPY PENDING
    until its copy is approved; judge_campaign must refuse it outright."""
    from .preflight import judge_campaign
    campaign = {
        "id": "c-placeholder", "name": "content/Ops/L2/Manager/11-250/content", "status": 0,
        "text_only": True, "bcc_list": ["luka+crm@riverwelldata.com"], "email_list": ["a@x.com"],
        "sequences": [{"steps": [{"type": "email", "delay": 0, "variants": [
            {"subject": "COPY PENDING", "body": "<div>COPY PENDING — see the draft</div>"}]}]}],
    }
    out = judge_campaign("c-placeholder", campaign, None)
    check("placeholder copy: campaign is not ok", out["ok"], False)
    check("placeholder copy: the failure names it",
          any("COPY PENDING" in f for f in out["failures"]), True)


def test_per_lead_copy_flag() -> None:
    """DS-5: `judge_campaign` marks a campaign whose copy carries the
    per-lead variables ({{subject_1}}/{{email_1}}/...) `per_lead_copy`; any
    other copy, and every LinkedIn campaign, is not."""
    from .preflight import judge_campaign

    def camp(cid, name, subject, body):
        return {"id": cid, "name": name, "status": 1, "text_only": True,
                "bcc_list": ["luka+crm@riverwelldata.com"], "email_list": ["a@x.com"],
                "sequences": [{"steps": [{"type": "email", "delay": 3, "variants": [
                    {"subject": subject, "body": body}]}]}]}
    out = judge_campaign("c-mag", camp("c-mag", "sales/Leasing/L4/C-suite/11-250/magnet",
                                       "{{subject_1}}", "{{email_1}}"), None)
    check("per-lead copy: per_lead_copy True", out["per_lead_copy"], True)
    out = judge_campaign("c-pod", camp("c-pod", "podcast/Leasing/L4/C-suite/11-250/guest-invite",
                                       "a thought", "Hi {{firstName}}, {{outreach_hook}}"), None)
    check("hook copy: per_lead_copy False", out["per_lead_copy"], False)
    check("a missing campaign: per_lead_copy False", judge_campaign("c-none", None, None)["per_lead_copy"],
          False)


def test_draft_campaign_flagged_not_failed() -> None:
    """A campaign cloned by campaign_reconcile is born Draft (status 0) and
    Instantly refuses to activate a campaign with no leads assigned — so the
    only possible order is push, then activate. Draft must not fail
    pre-flight; it is flagged `preflight:draft_needs_activation` so the go
    step knows to activate it after the push (2026-09-15)."""
    from .preflight import judge_campaign
    draft = {
        "id": "c-draft", "name": "Ops/l2/manager/11-250/owner-reporting", "status": 0,
        "bcc_list": ["luka+crm@riverwelldata.com"], "email_list": ["a@x.example"],
        "sequences": [{"steps": [{"delay": 0, "variants": [
            {"subject": "quick one", "body": "hello there"}]}]}],
    }
    accounts = {"a@x.example": {"first_name": "A", "last_name": "B"}}
    out = judge_campaign("c-draft", draft, accounts)
    check("draft campaign: ok", out["ok"], True)
    check("draft campaign: status check reads true", out["checks"]["status"], True)
    check("draft campaign: no status failure at all", out["failures"], [])
    check("draft campaign: carries the flag",
          "preflight:draft_needs_activation" in out["flags"], True)
    check("draft campaign: flag is a registered code",
          "preflight:draft_needs_activation" in FLAGS["preflight"], True)


def test_completed_campaign_still_fails() -> None:
    """Completed (3) is a real terminal state, not a not-yet-activated one —
    it must keep failing pre-flight exactly as before the Draft carve-out."""
    from .preflight import judge_campaign
    completed = {
        "id": "c-done", "name": "Ops/l2/manager/11-250/owner-reporting", "status": 3,
        "bcc_list": ["luka+crm@riverwelldata.com"], "email_list": ["a@x.example"],
        "sequences": [{"steps": [{"delay": 0, "variants": [
            {"subject": "quick one", "body": "hello there"}]}]}],
    }
    accounts = {"a@x.example": {"first_name": "A", "last_name": "B"}}
    out = judge_campaign("c-done", completed, accounts)
    check("completed campaign: not ok", out["ok"], False)
    check("completed campaign: status failure present",
          any("Completed" in f for f in out["failures"]), True)
    check("completed campaign: no draft flag", out["flags"], [])


def test_dispatch_needs_activation() -> None:
    """`Dispatcher.execute`'s report exposes `needs_activation`: every Draft
    campaign that received (or, dry run, would receive) at least one lead
    this run — the go step's punch list for what to activate after the
    push. Minimal duck-typed Attio/Instantly fakes, same shape as
    `test_ingest.py`'s `_FakeAttio`/`_FakeInstantly` (this file stays
    self-contained and does not import that one — see the module
    docstring)."""
    from .dispatch import Dispatcher, segment_key

    class _FakeAttio:
        def __init__(self, people, companies):
            self.dry_run, self.writes_skipped = True, 0
            self._records = {"people": list(people), "companies": list(companies),
                             "campaign_enrollments": []}
            self.entries = [{"parent_record_id": p["id"]["record_id"],
                             "id": {"entry_id": "e-" + p["id"]["record_id"]}}
                            for p in people]

        def _request(self, method, path, body=None):
            if method == "GET" and path == "/lists":
                return {"data": [{"api_slug": "campaign_queue", "id": {"list_id": "L"}}]}
            if method == "POST" and path == "/lists/L/entries/query":
                return {"data": self.entries}
            if method == "DELETE" and path.startswith("/lists/L/entries/"):
                return {}
            raise AssertionError(f"unexpected {method} {path}")

        def by_ids(self, obj, ids):
            ids = list(dict.fromkeys(i for i in ids if i))
            have = {r["id"]["record_id"]: r for r in self._records[obj]}
            return {i: have[i] for i in ids if i in have}

        def referencing(self, obj, attribute, ids, target_object="people"):
            return []

        def create(self, obj, values):
            self.writes_skipped += 1
            return None

    class _FakeInstantly:
        def __init__(self, campaigns, accounts):
            self.api_key, self.dry_run, self.pushes_skipped = "k", True, 0
            self._campaigns, self._accounts = campaigns, accounts

        def campaign(self, cid):
            return self._campaigns.get(cid)

        def accounts(self):
            return dict(self._accounts)

        def leads_by_email(self, emails):
            return {}

        def add_lead(self, cid, lead):
            self.pushes_skipped += 1
            return True

    co = _company("co-na")
    person = _person("p-na", company="co-na")
    draft_campaign = {
        "id": "cid-draft", "name": "Ops/l3/owner/11-250/triage-escalation", "status": 0,
        "bcc_list": ["luka+crm@riverwelldata.com"], "email_list": ["a@x.example"],
        "sequences": [{"steps": [{"delay": 0, "variants": [
            {"subject": "quick question", "body": "hello there"}]}]}],
    }
    attio = _FakeAttio([person], [co])
    inst = _FakeInstantly({"cid-draft": draft_campaign},
                          {"a@x.example": {"first_name": "A", "last_name": "B"}})
    d = Dispatcher(attio, inst, icp=_ICP)
    key = segment_key(person, co)[0]
    rep = d.execute({key: ["cid-draft"]})

    check("draft campaign passes pre-flight (routed around no longer, WP: pushed instead)",
          rep["preflight"]["campaigns"]["cid-draft"]["ok"], True)
    check("one lead actually routed", rep["routed"], 1)
    # WPL2 (2026-09-16): dispatch.py now names WHICH provider `StartCampaign`
    # (or Instantly/Smartlead's own activation) must run against — a bare
    # campaign id is no longer enough once a run can carry both channels.
    # `channel_for` defaults every id to 'Email' absent a routing `channels`
    # map, exactly as it does here.
    check("needs_activation lists the draft campaign with its push count",
          rep["needs_activation"],
          [{"campaign_id": "cid-draft", "name": draft_campaign["name"], "pushed": 1,
            "channel": "Email"}])

    # A Draft campaign nobody was routed into must not appear.
    attio2 = _FakeAttio([], [])
    inst2 = _FakeInstantly({"cid-draft": draft_campaign},
                           {"a@x.example": {"first_name": "A", "last_name": "B"}})
    d2 = Dispatcher(attio2, inst2, icp=_ICP)
    rep2 = d2.execute({key: ["cid-draft"]})
    check("no leads, no needs_activation entry", rep2["needs_activation"], [])


def test_hook_gate_shares_the_push_resolver() -> None:
    """One resolver, so a lead is never held twice for the same absent fact.

    The hook gate here used to read the record (`Attio.value(person,
    HOOK_VAR)`) while dispatch's push guard read `segment.flatten`'s output.
    Two readings of one fact is how a lead gets held at pre-flight for a hook
    the push guard believes it has (or the reverse). Both now ask
    `dispatch.resolve_required` over the payload Instantly actually receives.
    """
    from .dispatch import lead_payload, missing_required, resolve_required

    co = _company("co-hookshare")
    with_hook = Lead(person=_person("p-has-hook", company="co-hookshare",
                                    hook="saw the panel", hook_status=HOOK_APPROVED),
                     company=co, needs_hook=True)
    without = Lead(person=_person("p-no-hook", company="co-hookshare", hook=None),
                   company=co, needs_hook=True)

    def hook_codes(lead):
        fails, _ = judge_lead(lead, icp=_ICP, in_campaigns=set(),
                              gates=Gates(today=TODAY))
        return [c for c, _ in fails]

    check("the gate and the guard agree: hook present",
          (hook_codes(with_hook),
           missing_required(lead_payload(with_hook.person, co), ["outreach_hook"])),
          ([], []))
    check("the gate and the guard agree: hook absent",
          (hook_codes(without),
           missing_required(lead_payload(without.person, co), ["outreach_hook"])),
          (["hook"], ["outreach_hook"]))
    # The hook-approval gate reads the SAME resolved value, so it can never
    # fire on a hook the `hook` check above just called missing.
    unapproved = Lead(person=_person("p-draft-hook", company="co-hookshare",
                                     hook="saw the panel", hook_status="draft"),
                      company=co, needs_hook=True)
    check("approval judges the resolved hook, not a second reading",
          (hook_codes(unapproved),
           resolve_required(lead_payload(unapproved.person, co), "outreach_hook")),
          (["hook_not_approved"], "saw the panel"))


# ============================================================ WPL2 · LinkedIn

def _li_steps(body="Hi {{first_name}}, {{outreach_hook}}") -> tuple:
    """A clean two-step LinkedIn sequence: connection request (no subject,
    no body — `Variant.subject` carries the node kind, never an email
    subject) then one message, in the `{{token}}` syntax of the LinkedIn
    engine's copy doc."""
    return (
        Step(delay_after_days=0, variants=(Variant(subject="connection_request", body=""),)),
        Step(delay_after_days=3, variants=(Variant(subject="message", body=body),)),
    )


def test_linkedin_campaign_no_seat_blocking() -> None:
    """`no_seat` never fails the campaign — same precedent as
    `preflight:draft_needs_activation` (blocking_codes, not failures)."""
    camp = PCampaign(id="li-1", name="li/podcast/L4/Owner/no-note", status="active",
                     steps=_li_steps(), senders=())
    out = judge_campaign("li-1", camp, None, channel="LinkedIn")
    check("no senders: ok stays True", out["ok"], True)
    check("no senders: blocked on no_seat alone", out["blocking_codes"], ["no_seat"])
    check("no senders never lands in failures", out["failures"], [])

    seat = "seat-1"
    unhealthy = {seat: PAccount(email=seat, healthy=False)}
    camp2 = PCampaign(id="li-1b", name="li/podcast/L4/Owner/note", status="active",
                      steps=_li_steps(), senders=(seat,))
    out2 = judge_campaign("li-1b", camp2, unhealthy, channel="LinkedIn")
    check("an assigned but unhealthy seat still blocks on no_seat",
          (out2["ok"], out2["blocking_codes"]), (True, ["no_seat"]))

    healthy = {seat: PAccount(email=seat, healthy=True)}
    out3 = judge_campaign("li-1b", camp2, healthy, channel="LinkedIn")
    check("a healthy assigned seat clears no_seat",
          (out3["ok"], out3["blocking_codes"]), (True, []))

    # accounts not fetched at all: never falsely blocks a non-empty sender
    # list (same "unchecked, not failed" posture as the Email sender check).
    out4 = judge_campaign("li-1b", camp2, None, channel="LinkedIn")
    check("accounts unfetched, senders present: no_seat does not fire",
          out4["blocking_codes"], [])


def test_linkedin_campaign_sequence_missing() -> None:
    seat = "seat-1"
    healthy = {seat: PAccount(email=seat, healthy=True)}
    one_step = (Step(delay_after_days=0, variants=(Variant(subject="connection_request", body=""),)),)
    camp = PCampaign(id="li-2", name="li/mentorship/L4/Owner/note", status="active",
                     steps=one_step, senders=(seat,))
    out = judge_campaign("li-2", camp, healthy, channel="LinkedIn")
    check("a 1-step sequence: ok True, blocked on sequence_missing alone",
          (out["ok"], out["blocking_codes"]), (True, ["sequence_missing"]))
    check("sequence_missing never lands in failures", out["failures"], [])


def test_linkedin_campaign_skips_email_only_checks() -> None:
    """Empty step-1 subject and no BCC are both Email-only checks — a
    LinkedIn message has no subject line and LinkedIn has no BCC concept."""
    seat = "seat-1"
    healthy = {seat: PAccount(email=seat, healthy=True)}
    steps = (
        Step(delay_after_days=0, variants=(Variant(subject="", body=""),)),
        Step(delay_after_days=0, variants=(Variant(subject="", body="hi there"),)),
    )
    camp = PCampaign(id="li-3", name="li/content/L2/Manager/no-note", status="active",
                     steps=steps, senders=(seat,), bcc=())
    out = judge_campaign("li-3", camp, healthy, channel="LinkedIn")
    check("empty step-1 subject and no bcc: still ok for a LinkedIn campaign",
          (out["ok"], out["failures"]), (True, []))


def test_linkedin_campaign_keeps_em_dash_and_copy_pending_checks() -> None:
    seat = "seat-1"
    healthy = {seat: PAccount(email=seat, healthy=True)}
    em_steps = (
        Step(delay_after_days=0, variants=(Variant(subject="connection_request", body=""),)),
        Step(delay_after_days=3, variants=(Variant(subject="message", body=f"hi {EM_DASH} there"),)),
    )
    camp = PCampaign(id="li-4", name="li/sales/L3/Ops/note", status="active",
                     steps=em_steps, senders=(seat,))
    out = judge_campaign("li-4", camp, healthy, channel="LinkedIn")
    check("em dash still fails a LinkedIn campaign", out["ok"], False)
    check("em dash failure names the step", any("em dash" in f for f in out["failures"]), True)

    pending_steps = (
        Step(delay_after_days=0, variants=(Variant(subject="connection_request", body=""),)),
        Step(delay_after_days=3, variants=(Variant(subject="message", body=COPY_PENDING),)),
    )
    camp2 = PCampaign(id="li-5", name="li/sales/L3/Ops/no-note", status="active",
                      steps=pending_steps, senders=(seat,))
    out2 = judge_campaign("li-5", camp2, healthy, channel="LinkedIn")
    check("COPY PENDING still fails a LinkedIn campaign", out2["ok"], False)


def test_linkedin_campaign_unhealthy_status_fails() -> None:
    """A LinkedIn campaign whose normalised status is `unhealthy` — a
    non-sendable status — fails pre-flight with no new code, exactly like
    an Email campaign would."""
    camp = PCampaign(id="li-6", name="li/podcast/L4/Owner/no-note", status="unhealthy",
                     steps=_li_steps(), senders=("seat-1",))
    out = judge_campaign("li-6", camp, None, channel="LinkedIn")
    check("an unhealthy LinkedIn campaign fails pre-flight", out["ok"], False)


def test_linkedin_double_brace_variables() -> None:
    """LinkedIn copy is written in `{{token}}` syntax — the LinkedIn
    engine's copy doc (copy_doc.LINKEDIN_COPY_DOC),
    rendered by `render_linkedin` — the same syntax as Email copy, so one
    pattern reads both channels. `channel=` is kept on `copy_variables`/
    `copy_required_vars` for signature stability only."""
    camp = PCampaign(
        id="li-7", name="li/mentorship/L4/Owner/note", status="active",
        steps=(Step(delay_after_days=0, variants=(Variant(subject="connection_request", body=""),)),
              Step(delay_after_days=3, variants=(Variant(
                  subject="message",
                  body="Hi {{first_name}}, {{outreach_hook}} - {{sender_first_name}}"),))),
        senders=("seat-1",))

    found = copy_variables(camp, channel="LinkedIn")
    check("double-brace variables picked up on a LinkedIn campaign",
          found, {"first_name", "outreach_hook", "sender_first_name"})
    check("the channel never changes what is read: Email reads the same set",
          copy_variables(camp, channel="Email"), found)

    required = copy_required_vars(camp, channel="LinkedIn")
    check("sender_first_name excluded — the seat's own sender variable, never a lead fact",
          "sender_first_name" in required, False)
    check("outreach_hook is still a required lead variable",
          "outreach_hook" in required, True)

    out = judge_campaign("li-7", camp, None, channel="LinkedIn")
    check("uses_hook true from the double-brace {{outreach_hook}}", out["uses_hook"], True)
    check("copy_required_vars reported from the real LinkedIn copy",
          out["copy_required_vars"], ["first_name", "outreach_hook"])

    # A single-brace `{token}` is not a variable in any channel's copy, so
    # a LinkedIn campaign carrying that retired syntax never reads as using
    # the hook.
    single_brace = PCampaign(
        id="li-8", status="active",
        steps=(Step(variants=(Variant(subject="x", body="Hi {first_name}, {outreach_hook}"),)),))
    check("single-brace text is not read as a variable on LinkedIn",
          copy_variables(single_brace, channel="LinkedIn"), set())
    check("single-brace text never sets uses_hook on a LinkedIn campaign",
          judge_campaign("li-8", single_brace, None, channel="LinkedIn")["uses_hook"], False)


def test_seat_report() -> None:
    class _Provider:
        def __init__(self, accounts=None, raises=False):
            self._accounts, self._raises = accounts, raises

        def accounts(self):
            if self._raises:
                raise RuntimeError("seat read timed out")
            return self._accounts

    connected = {"a@x.example": PAccount(email="a@x.example", healthy=True),
                "b@x.example": PAccount(email="b@x.example", healthy=False)}
    check("normal read: seats and connected counted",
          seat_report(_Provider(connected)),
          {"checked": True, "seats": 2, "connected": 1, "error": None})

    # A live read answering zero seats IS the real, reportable fact, never
    # "unchecked."
    check("a real zero: checked True, not False",
          seat_report(_Provider({})),
          {"checked": True, "seats": 0, "connected": 0, "error": None})

    result = seat_report(_Provider(raises=True))
    check("a raised call: checked False, error carries the vendor text",
          (result["checked"], result["seats"], result["connected"],
           "timed out" in (result["error"] or "")),
          (False, 0, 0, True))


def test_linkedin_lead_no_profile_url() -> None:
    co = _company("co-li-noprofile")
    lead = Lead(person=_person("p-li-noprofile", email=None, company="co-li-noprofile"),
               company=co, channel="LinkedIn")
    f, _ = judge_lead(lead, icp=_ICP, in_campaigns=set())
    check("a LinkedIn lead with no linkedin value fails no_profile_url",
          [c for c, _ in f], ["no_profile_url"])

    has_url = Lead(person=_person("p-li-hasurl", email=None, company="co-li-noprofile",
                                  linkedin="https://www.linkedin.com/in/hasurl"),
                   company=co, channel="LinkedIn")
    check("a LinkedIn lead WITH a linkedin value: no_profile_url never fires",
          judge_lead(has_url, icp=_ICP, in_campaigns=set()), ([], []))


def test_do_not_contact_both_channels() -> None:
    email_dnc = Lead(person=_person("p-dnc-email", do_not_contact=True), company=None)
    f, _ = judge_lead(email_dnc, icp=_ICP, in_campaigns=set())
    check("Email do_not_contact fails at pre-flight too",
          [c for c, _ in f], ["do_not_contact"])

    li_dnc = Lead(person=_person("p-dnc-li", email=None, do_not_contact=True,
                                 linkedin="https://www.linkedin.com/in/dnc"),
                 company=None, channel="LinkedIn")
    f2, _ = judge_lead(li_dnc, icp=_ICP, in_campaigns=set())
    check("LinkedIn do_not_contact fails too, same code",
          [c for c, _ in f2], ["do_not_contact"])

    clean = Lead(person=_person("p-not-dnc", do_not_contact=False), company=None)
    check("do_not_contact=False never fires the check",
          "do_not_contact" not in [c for c, _ in judge_lead(clean, icp=_ICP, in_campaigns=set())[0]],
          True)


def test_linkedin_lead_campaign_codes_precedence() -> None:
    co = _company("co-li-codes")
    lead = Lead(person=_person("p-li-noseat", email=None, company="co-li-codes",
                               linkedin="https://www.linkedin.com/in/noseat"),
               company=co, channel="LinkedIn", campaign_codes=("no_seat",))
    f, _ = judge_lead(lead, icp=_ICP, in_campaigns=set())
    check("campaign_codes surfaces its own bare code as a failure",
          [c for c, _ in f], ["no_seat"])

    precedence = {code: i for i, code in enumerate(PREFLIGHT_PRECEDENCE)}
    check("no_seat sits ahead of account_cap in precedence",
          precedence["no_seat"] < precedence["account_cap"], True)
    check("sequence_missing sits ahead of account_cap in precedence",
          precedence["sequence_missing"] < precedence["account_cap"], True)


def test_linkedin_account_cap_is_two_email_stays_four() -> None:
    """decisions.md 2026-09-16: 2 people per account per 14 days on
    LinkedIn; Email keeps 4. Slice collision stays channel-blind, so every
    lead here is given a distinct slice — this proves the CAP, not
    collision."""
    co = _company("co-mixed-cap")

    def li_lead(rid, slice_):
        person = _person(rid, email=None, company="co-mixed-cap", slice=slice_,
                         linkedin=f"https://www.linkedin.com/in/{rid}")
        return Lead(person=person, company=co, channel="LinkedIn")

    def email_lead(rid, slice_):
        return Lead(person=_person(rid, email=f"{rid}@x.example", company="co-mixed-cap",
                                   slice=slice_),
                   company=co, channel="Email")

    leads = [li_lead("li-1", "Ops/L2/sales"), li_lead("li-2", "Ops/L3/sales"),
            li_lead("li-3", "Ops/L4/sales"), email_lead("em-1", "Leasing/L2/sales")]
    v = judge_batch(leads, icp=_ICP, membership={}, gates=None)
    codes = {f["record_id"]: f["code"] for f in v["failures"]}
    check("first two LinkedIn leads at the account pass",
          ("li-1" in codes, "li-2" in codes), (False, False))
    check("the third LinkedIn lead hits the 2-per-account LinkedIn cap",
          codes.get("li-3"), "batch_account_cap")
    check("the LinkedIn cap names 2, not the Email cap of 4",
          "cap (2)" in next(f["reason"] for f in v["failures"] if f["record_id"] == "li-3"), True)
    check("the Email lead at the same account is unaffected by the LinkedIn cap",
          "em-1" in codes, False)
    check("CHANNEL_ACCOUNT_CAP matches decisions.md",
          CHANNEL_ACCOUNT_CAP, {"Email": 4, "LinkedIn": 2})


def test_judge_batch_lead_cap_email_only() -> None:
    over = {"held": 24_800, "incoming": 300, "limit": WORKSPACE_LEAD_CAP,
           "free": 200, "would_be": 25_100, "over": True, "campaigns": 40}
    gates = Gates(today=TODAY, lead_cap=over)

    email_lead = Lead(person=_person("p-cap-email", email="e@x.example"), company=None)
    li_lead = Lead(person=_person("p-cap-li", email=None,
                                  linkedin="https://www.linkedin.com/in/cap"),
                   company=None, channel="LinkedIn")

    v = judge_batch([email_lead, li_lead], icp=_ICP, membership={}, gates=gates)
    codes = {f["record_id"]: f["code"] for f in v["failures"]}
    check("the Email lead is refused lead_cap", codes.get("p-cap-email"), "lead_cap")
    check("the LinkedIn lead is judged normally, never refused lead_cap",
          codes.get("p-cap-li") != "lead_cap", True)


def test_linkedin_key_normalisation() -> None:
    check("strips, lowercases, and trims one trailing slash",
          linkedin_key(" HTTPS://WWW.LinkedIn.com/in/Jane/ "),
          "https://www.linkedin.com/in/jane")
    check("no trailing slash: unchanged besides strip/lowercase",
          linkedin_key("https://www.linkedin.com/in/Jane"),
          "https://www.linkedin.com/in/jane")
    check("None in, None out", linkedin_key(None), None)
    check("empty string in, None out", linkedin_key(""), None)
    check("only ever strips ONE trailing slash", linkedin_key("https://x.example//"),
          "https://x.example/")

    person = _person("p-li-identity", email=None,
                     linkedin="https://www.linkedin.com/in/Jane/")
    lead = Lead(person=person, company=None, channel="LinkedIn")
    check("Lead.identity applies the same normalisation for LinkedIn",
          lead.identity, "https://www.linkedin.com/in/jane")

    email_lead = Lead(person=_person("p-email-identity", email="Dana@X.Example"), company=None)
    check("Lead.identity for Email is the lowercased email, untouched by linkedin_key",
          email_lead.identity, "dana@x.example")


class _StubLinkedInProvider:
    """Minimal LinkedIn-provider stand-in for `check_leads`'s
    `linkedin_provider`: just `api_key` and `campaigns_holding`. Returns its
    membership map RAW (differently cased, trailing slash included) — the
    point of this fixture is proving `check_leads` normalises it, not that
    the stub already did."""

    def __init__(self, *, api_key="k", membership=None):
        self.api_key = api_key
        self._membership = membership or {}

    def campaigns_holding(self, keys):
        return dict(self._membership)


def test_check_leads_merges_linkedin_membership_normalised() -> None:
    person = _person("p-li-merge", email=None,
                     linkedin="https://www.linkedin.com/in/Jane/")
    lead = Lead(person=person, company=None, channel="LinkedIn")

    email_provider = _StubInstantly(analytics=[])
    li_provider = _StubLinkedInProvider(
        membership={"HTTPS://WWW.LINKEDIN.COM/IN/JANE": {"li-cid-1"}})

    v = check_leads(email_provider, [lead], icp=_ICP, linkedin_provider=li_provider)
    codes = {f["record_id"]: f["code"] for f in v["failures"]}
    check("normalised membership match fails in_campaign despite spelling differences",
          codes.get("p-li-merge"), "in_campaign")

    # No LinkedIn provider at all: the LinkedIn lead is judged with no
    # membership fact rather than crashing.
    v2 = check_leads(email_provider, [lead], icp=_ICP, linkedin_provider=None)
    check("no linkedin_provider given: LinkedIn lead judged, no in_campaign failure",
          v2["failures"], [f for f in v2["failures"] if f["code"] != "in_campaign"])



def test_fetch_accounts_skips_warmup_stats_and_survives_network_errors():
    """2026-10-12: the pre-flight read every mailbox's warm-up stats (143
    calls) and one timeout killed the dispatch. It needs only health and
    name, so it asks for the list alone, and a network error is "not
    checked" (None), never a crash."""
    from .preflight import fetch_accounts

    class Smartleadish:
        def __init__(self, fail=None):
            self.fail, self.flags = fail, []

        def accounts(self, *, warmup_stats=True):
            self.flags.append(warmup_stats)
            if self.fail:
                raise self.fail
            return {}

    class Plain:
        def accounts(self):
            return {}

    p = Smartleadish()
    fetch_accounts(p)
    check("asks Smartlead for accounts without warm-up stats", p.flags, [False])
    check("a provider without the flag still works", fetch_accounts(Plain()), {})
    check("a timeout is 'not checked', not a crash",
          fetch_accounts(Smartleadish(fail=TimeoutError("timed out"))), None)


# ------------------------------------------------ canaries (F22.1, F22.8)

CANARY_COMPANY = "Nairon E2E Canary"


def _with_canary_helper(fn) -> None:
    """Run `fn` with `tools.ingest.canary` importable. W5a ships the real
    `canary.is_canary`; until it merges, a stub with the §3.14 contract
    (an e2e address AND the company `Nairon E2E Canary`) stands in."""
    import importlib
    import types
    try:
        importlib.import_module("tools.ingest.canary")
        fn()
        return
    except ImportError:
        pass
    from . import sales_send
    stub = types.ModuleType("tools.ingest.canary")
    stub.is_canary = lambda email, company_name: bool(
        sales_send.is_e2e(email) and str(company_name or "").strip() == CANARY_COMPANY)
    sys.modules["tools.ingest.canary"] = stub
    try:
        fn()
    finally:
        sys.modules.pop("tools.ingest.canary", None)


def _canary_company(rid="co-canary", name=CANARY_COMPANY) -> dict:
    co = _company(rid, name, size="11-50")
    co["values"]["domains"] = [{"domain": "e2e-canary.naironai.com"}]
    co["values"]["icp_status"] = [{"option": {"title": "In ICP"}}]
    return co


_CANARY_LEVELS = (("L4", "CEO"), ("L3", "Head of Leasing"), ("L2", "Leasing Manager"),
                  ("L1", "Leasing Agent"), ("L2", "Leasing Manager"), ("L1", "Leasing Agent"))


def _canaries(company_id: str, tag="s2") -> list[Lead]:
    """The 6-canary set: a single-word first name, a last name, a level,
    a distinct slice, Verified, an e2e address, all at one company."""
    leads = []
    for i, (level, _title) in enumerate(_CANARY_LEVELS):
        p = _person(f"p-can{i}", first=f"Cana{chr(97 + i)}", last="Ry",
                    email=f"lukaeric+e2e-{tag}-c{i}@naironapp.com", company=company_id,
                    target_level=level, slice=f"Leasing/{level}/sales-{i}",
                    hook_status=HOOK_APPROVED)
        leads.append(Lead(person=p, company=None))
    return leads


def test_canary_exemption_is_narrow() -> None:
    """F22.8: a canary (`canary.is_canary`) skips only the account rules
    (account_state, slice_active, account_cap, slice_collision,
    batch_account_cap). Person rules (in_campaign, ...) stay; the same
    people at a real company are held; an e2e address under another
    company is not a canary."""
    from . import preflight as pf

    def run() -> None:
        canary_co = _canary_company()
        # The canary account looks full and cooling: 4 active, one slice taken.
        busy = _account_view("Cooling", reason="sequence ended, cooldown",
                             next_sweep=date(2026, 9, 30),
                             active_person_ids=("a1", "a2", "a3", "a4"),
                             active_slices=("Leasing/L4/sales-0",))
        gates = Gates(today=TODAY, account_views={"co-canary": busy})
        leads = _canaries("co-canary")
        for lead in leads:
            lead.company = canary_co
        check("canary: is_canary_lead holds for the 6", [pf.is_canary_lead(l) for l in leads],
              [True] * 6)
        v = judge_batch(leads, icp=_ICP, membership={}, gates=gates)
        check("canary: the 6-canary set at one company gives 0 holds", v["failures"], [])

        # The same 6 people at a real company with the same account view:
        # still held (account_cooling on every one).
        real_co = _company("co-real", "Atrium Management Company")
        real = _canaries("co-real")
        for lead in real:
            lead.company = real_co
        gates_real = Gates(today=TODAY, account_views={"co-real": busy})
        v = judge_batch(real, icp=_ICP, membership={}, gates=gates_real)
        check("canary: the same 6 people at a real company are all held",
              sorted({f["record_id"] for f in v["failures"]}), sorted(l.record_id for l in real))
        check("canary: at a real company the account rule holds them",
              {f["code"] for f in v["failures"]} >= {"account_cooling"}, True)

        # A real company with an In-sequence, capped view: account_cap and
        # batch_account_cap hold the real ones, never the canaries.
        capped = _account_view("In sequence", reason="4 active",
                               active_person_ids=("a1", "a2", "a3", "a4"),
                               active_slices=("Leasing/L4/sales-0",))
        v = judge_batch(real, icp=_ICP, membership={},
                        gates=Gates(today=TODAY, account_views={"co-real": capped}))
        check("canary: real people at a capped account are held account_cap/slice_active",
              {f["code"] for f in v["failures"]} & {"account_cap", "slice_active"} != set(), True)
        v = judge_batch(leads, icp=_ICP, membership={},
                        gates=Gates(today=TODAY, account_views={"co-canary": capped}))
        check("canary: canaries at a capped account pass", v["failures"], [])

        # A canary already in a campaign is still held (person rule).
        first = leads[0]
        v = judge_batch([first], icp=_ICP,
                        membership={first.identity: {"4123456"}}, gates=gates)
        check("canary: a canary already in a campaign is still held in_campaign",
              [f["code"] for f in v["failures"]], ["in_campaign"])

        # An e2e address under another company is not a canary.
        other = Lead(person=_person("p-e2e-other", email="lukaeric+e2e-s2-x@naironapp.com",
                                    company="co-real", slice="Leasing/L2/x",
                                    hook_status=HOOK_APPROVED), company=real_co)
        check("canary: an e2e address under another company is not a canary",
              pf.is_canary_lead(other), False)
        f, _ = judge_lead(other, icp=_ICP, in_campaigns=set(), gates=gates_real)
        check("canary: that e2e address is held by the account rule",
              [c for c, _ in f], ["account_cooling"])
        # A canary-company person with a real address is not a canary either.
        realmail = Lead(person=_person("p-realmail", email="bob@acme.com", company="co-canary",
                                       hook_status=HOOK_APPROVED), company=canary_co)
        check("canary: a real address at the canary company is not a canary",
              pf.is_canary_lead(realmail), False)

    _with_canary_helper(run)
    # Without the helper (W5a not merged and no stub): nobody is a canary.
    import importlib
    try:
        importlib.import_module("tools.ingest.canary")
        have_real = True
    except ImportError:
        have_real = False
    if not have_real:
        lead = _canaries("co-canary")[0]
        lead.company = _canary_company()
        check("canary: no helper module, no exemption (fail closed)",
              pf.is_canary_lead(lead), False)


def test_canary_records_pass_qualify_and_are_sendable() -> None:
    """F22.1: the real `qualify_coded` on the frozen canary company and
    person records gives 0 fails, and the person is sendable."""
    from .qualify import load_icp, qualify_coded
    from .write import record_sendable
    co = _canary_company()
    for i, (level, title) in enumerate(_CANARY_LEVELS[:4]):
        p = _person(f"p-frozen{i}", first="Cana", last="Ry",
                    email=f"lukaeric+e2e-s2-l{level[1]}@naironapp.com", company="co-canary",
                    target_level=level, slice=f"Leasing/{level}/canary")
        p["values"]["job_title"] = [{"value": title}]
        fails, _flags = qualify_coded(co, p, load_icp())
        check(f"canary {level}: qualify_coded gives 0 fails", fails, [])
        check(f"canary {level}: sendable", record_sendable(p), True)


TESTS = (
    test_per_lead_copy_flag,
    test_canary_exemption_is_narrow,
    test_canary_records_pass_qualify_and_are_sendable,
    test_fetch_accounts_skips_warmup_stats_and_survives_network_errors,
    test_placeholder_copy_fails_the_campaign,
    test_draft_campaign_flagged_not_failed,
    test_completed_campaign_still_fails,
    test_dispatch_needs_activation,
    test_verification_age_days,
    test_judge_lead_no_gates_unchanged,
    test_judge_lead_first_name_reads_full_name,
    test_judge_lead_size_rule10,
    test_judge_lead_account_state,
    test_judge_lead_account_cap_and_slice_active,
    test_judge_lead_stale_verification,
    test_judge_lead_hook_approval,
    test_judge_batch_account_cap_and_slice_collision,
    test_judge_batch_lead_cap,
    test_judge_batch_catch_all_cap,
    test_check_leads_builds_gates_and_fetches_cap,
    test_check_leads_strict_no_key_fails_all,
    test_check_leads_rebuild_preserves_caller_gates,
    test_fetch_account_views,
    test_fetch_lead_cap,
    test_fleet_capacity,
    test_fetch_live_senders,
    test_report_capacity_and_lead_cap,
    test_reasons_code_maps_cover_every_bare_code,
    test_precedence_multi_code,
    test_hook_gate_shares_the_push_resolver,
    test_gate_fixture_all_codes_reachable,
    test_linkedin_campaign_no_seat_blocking,
    test_linkedin_campaign_sequence_missing,
    test_linkedin_campaign_skips_email_only_checks,
    test_linkedin_campaign_keeps_em_dash_and_copy_pending_checks,
    test_linkedin_campaign_unhealthy_status_fails,
    test_linkedin_double_brace_variables,
    test_seat_report,
    test_linkedin_lead_no_profile_url,
    test_do_not_contact_both_channels,
    test_linkedin_lead_campaign_codes_precedence,
    test_linkedin_account_cap_is_two_email_stays_four,
    test_judge_batch_lead_cap_email_only,
    test_linkedin_key_normalisation,
    test_check_leads_merges_linkedin_membership_normalised,
)


def main(argv: list[str] | None = None) -> int:
    report_flag = argv is not None and "--report" in argv
    if argv is None:
        report_flag = "--report" in sys.argv[1:]

    # Several tests above call `Dispatcher.execute()` with its default
    # `write_run_report=True` and no `report_dir` (they predate that flag
    # and are testing pre-flight's own judgments, not dispatch's report
    # plumbing) — left alone, each one writes a real
    # `tools/ingest/runs/<date>-dispatch[-N].json` file every time this
    # module is run directly (`python3 -m tools.ingest.test_preflight`,
    # not through test_ingest.py's own `_no_real_run_reports()` wrapper).
    # `isolated_runs()` redirects every one of those writes into a tempdir
    # for the duration of the suite; the `--report` evidence write below
    # runs OUTSIDE this block on purpose, so `wp6b-gate-fixture.json` still
    # lands in the real, committed `tools/ingest/runs/` exactly as before.
    _before_runs = real_runs_snapshot()
    with isolated_runs():
        for fn in TESTS:
            fn()
    check("no test in this suite wrote to the real tools/ingest/runs/ directory",
          sorted(real_runs_snapshot() - _before_runs), [])

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} preflight (WP6b gate) tests passed")

    if report_flag:
        led, notes = _build_gate_fixture()
        # Pinned, not `now_iso()`: the unit's required evidence filename is
        # the literal `2026-09-15-wp6b-gate-fixture.json` — real UTC on the
        # host can sit on either side of midnight relative to the session's
        # "today" (Dubai, UTC+4), which would otherwise misname the file.
        started = "2026-09-15T00:00:00Z"
        path, built = write_report(
            tool="ingest", label="wp6b-gate-fixture", ledger=led,
            started=started, ended=now_iso(), applied=False,
            extra={"notes": notes, "codes_covered": sorted(REASONS["preflight"])},
        )
        print(f"evidence written: {path} (balanced={built['balanced']})")
        if not built["balanced"]:
            print(built["unbalanced"], file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
