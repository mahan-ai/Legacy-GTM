"""`--scope batch|queue` (contract C3, speed-up 2026-10-16) and the two
dispatch-report facts of contract C2 (`throttled`,
`ratelimit_min_remaining`), plus the end-of-run invitations read that an
email provider with no invitations count no longer repeats.

The claim under test: a batch-scoped run (only the routing's `people`
loaded from the queue) routes, holds and pushes EXACTLY what the full-queue
read does, on a fixture queue built to make the two disagree if they can:
batch and non-batch people interleaved in one segment key, a segment split
evenly over two campaigns (so the order people reach `assign()` matters),
a re-touch history, a pinned pick, a lead already in a campaign, a held
hook, a LinkedIn pick, a pick with no email, a deleted record on each side
and a pick that never reached the queue. The one allowed difference is the
non-batch deleted record: never read in batch scope, it counts as
`not_in_batch` there instead of `ghost_entry`.

Imports the shared fakes from test_ingest.py (safe: its tests run only
under its own `__main__` guard).

    python3 -m tools.ingest.test_dispatch_scope
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile

from . import dispatch
from .dispatch import (CHANNELS_KEY, PEOPLE_KEY, PERSON_CAMPAIGN_KEY, PERSON_CHANNEL_KEY, SCOPES,
                       Dispatcher, segment_key)
from .test_ingest import (_ICP, _FakeAttio, _FakeInstantly, _FakeUnipile, _attio_class, _campaign,
                          _company, _env_without, _json_file, _li_campaign, _person, _swap)

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _stage(report: dict, name: str) -> dict:
    return next(s for s in report["ledger"] if s["name"] == name)


# ------------------------------------------------------------------ fixture

def _fixture():
    """(queue people in entry order, companies, enrollments, membership,
    routing, email campaigns, LinkedIn campaigns, ghost entries in order)."""
    companies, people = [], []

    def add(pid, *, seniority="Owner/Founder", company=None, email=True, **kw):
        co = company or f"co-{pid}"
        if not any(c["id"]["record_id"] == co for c in companies):
            companies.append(_company(co, name=f"Co {pid}"))
        people.append(_person(pid, "Pat", pid, f"{pid}@x.example" if email else None,
                              company=co, seniority=seniority, **kw))

    # Segment A (Email, two campaigns: an even split), batch and non-batch
    # interleaved so a different load order would change who gets which.
    for i in range(6):
        add(f"nA{i}")
        add(f"pA{i}")
    add("pA-hist")                      # already been through cid-a1's use case
    add("pA-pin")                       # the planner pinned it to cid-a2
    add("pA-member")                    # already in a Smartlead campaign: dequeued
    add("pA-draft", hook_status="draft")            # hook not approved: held
    add("pA-noemail", email=False, linkedin="https://www.linkedin.com/in/pa-noemail")
    # Segment B (Email, one campaign); pB1 and pB2 share a company.
    for i in range(3):
        add(f"nB{i}", seniority="Director")
    add("pB0", seniority="Director")
    add("pB1", seniority="Director", company="co-shared")
    add("pB2", seniority="Director", company="co-shared")
    # LinkedIn segment.
    for pid in ("nL0", "pL0", "pL1"):
        add(pid, seniority="VP", linkedin=f"https://www.linkedin.com/in/{pid}", location=("WA", "US"))

    by_id = {c["id"]["record_id"]: c for c in companies}
    key = {pid: segment_key(p, by_id[p["values"]["company"][0]["target_record_id"]])[0]
           for p in people for pid in [p["id"]["record_id"]]}
    key_a, key_b, key_li = key["pA0"], key["pB0"], key["pL0"]
    check("fixture: three distinct segments", len({key_a, key_b, key_li}), 3)
    check("fixture: batch and non-batch share each key",
          (key["nA0"] == key_a, key["nB0"] == key_b, key["nL0"] == key_li), (True, True, True))

    email_campaigns = {
        "cid-a1": _campaign(id="cid-a1", name="Sales/l4/owner/11-250/uc-one"),
        "cid-a2": _campaign(id="cid-a2", name="Sales/l4/owner/11-250/uc-two"),
        "cid-b": _campaign(id="cid-b", name="Sales/l3/director/11-250/uc-three"),
    }
    li_campaigns = {"cid-li": _li_campaign("cid-li", "li/podcast/L4/Owner/no-note")}
    enrollments = [{"id": {"record_id": "enr-hist"}, "values": {
        "person": [{"target_record_id": "pA-hist"}],
        "campaign_name": [{"value": "Sales/l4/owner/11-250/uc-one"}],
        "instantly_campaign_id": [{"value": "cid-old"}]}}]
    membership = {"pa-member@x.example": {"cid-elsewhere"}}

    batch = (["p-gone"] + [f"pA{i}" for i in range(6)]
             + ["pA-hist", "pA-pin", "pA-member", "pA-draft", "pA-noemail", "pB0", "pB1", "pB2",
                "pL0", "pL1", "p-never"])
    routing = {
        key_a: ["cid-a1", "cid-a2"], key_b: ["cid-b"], key_li: ["cid-li"],
        CHANNELS_KEY: {"cid-a1": "Email", "cid-a2": "Email", "cid-b": "Email", "cid-li": "LinkedIn"},
        PERSON_CHANNEL_KEY: {"pL0": "LinkedIn", "pL1": "LinkedIn", "nL0": "LinkedIn"},
        PERSON_CAMPAIGN_KEY: {"pA-pin": "cid-a2"},
        PEOPLE_KEY: batch,
    }
    return people, companies, enrollments, membership, routing, email_campaigns, li_campaigns, ["n-gone", "p-gone"]


# 26 queued people plus the two deleted records' entries.
N_ENTRIES = 28


def _run(scope: str, *, dry_run: bool, routing=None):
    people, companies, enrollments, membership, base, camps, li_camps, ghosts = _fixture()
    attio = _FakeAttio(people, companies, enrollments, dry_run=dry_run, ghost_entries=ghosts)
    email = _FakeInstantly(camps, membership=membership, dry_run=dry_run)
    li = _FakeUnipile(li_camps, membership={}, dry_run=dry_run)
    report = Dispatcher(attio, email, icp=_ICP, linkedin_provider=li).execute(
        routing if routing is not None else base, write_run_report=False, scope=scope)
    return report, attio, email, li


def _outcome(report, attio, email, li, batch_ids):
    """Everything a run decided for the batch's own people."""
    stops, flags = {}, []
    for st in report["ledger"]:
        for r in st.get("stopped") or []:
            if r["id"] in batch_ids:
                stops[r["id"]] = (st["name"], r["reason"], r["detail"])
        flags += sorted((st["name"], r["id"], r["reason"], r["detail"]) for r in st.get("flags") or []
                        if r["id"] in batch_ids)
    return {
        "enrolled": {pid: v.get("campaign_name") for pid, v in attio.created.items()},
        "email_pushes": sorted(e for k, e in email.log if k == "add_lead"),
        "li_pushes": sorted(u for k, u in li.log if k == "add_lead_li"),
        "dequeued": sorted(e for k, e in attio.log if k == "delete"),
        "stops": stops,
        "flags": flags,
        "passed": {st["name"]: st["passed"] for st in report["ledger"] if st["name"] != "dispatch"},
        **{k: report[k] for k in ("routed", "pushed", "by_campaign", "held_preflight", "already_in_instantly",
                                  "exhausted_use_cases", "unrouted_people", "held_missing_variables",
                                  "picks_not_in_queue", "batch_people", "held_review")},
    }


# ------------------------------------------------------------------ tests

def test_batch_scope_routes_exactly_like_the_full_read() -> None:
    batch_ids = set(_fixture()[4][PEOPLE_KEY])
    for dry in (False, True):
        tag = "dry" if dry else "apply"
        full, a_full, e_full, l_full = _run("queue", dry_run=dry)
        scoped, a_scoped, e_scoped, l_scoped = _run("batch", dry_run=dry)
        for name, rep in (("queue", full), ("batch", scoped)):
            check(f"{tag} {name}: balanced", (rep["balanced"], rep["unbalanced"]), (True, []))
        got_full = _outcome(full, a_full, e_full, l_full, batch_ids)
        got_scoped = _outcome(scoped, a_scoped, e_scoped, l_scoped, batch_ids)
        check(f"{tag}: the batch's routes, holds and pushes are identical", got_scoped, got_full)
        check(f"{tag}: the fixture exercises something (people went)", full["routed"] >= 8, True)
        if not dry:
            enrolled = got_full["enrolled"]
            check("apply: the even split is over both campaigns",
                  {v for k, v in enrolled.items() if k.startswith("pA")} >=
                  {"Sales/l4/owner/11-250/uc-one", "Sales/l4/owner/11-250/uc-two"}, True)
            check("apply: the re-touch rule held (pA-hist never re-enters uc-one)",
                  enrolled.get("pA-hist"), "Sales/l4/owner/11-250/uc-two")
            check("apply: the pin held", enrolled.get("pA-pin"), "Sales/l4/owner/11-250/uc-two")
            check("apply: the LinkedIn picks went to the engine",
                  sorted(got_full["li_pushes"]), ["https://www.linkedin.com/in/pL0", "https://www.linkedin.com/in/pL1"])
            check("apply: no non-batch person was touched",
                  [p for p in enrolled if p.startswith("n")], [])
        check(f"{tag}: the stops a full read makes for the batch, by reason",
              sorted({v for v in got_full["stops"].values()}) != [], True)
        # The one allowed difference: the non-batch deleted record.
        check(f"{tag}: not_in_batch differs only by the non-batch deleted record",
              scoped["not_in_batch"] - full["not_in_batch"], 1)
        n_full = {r["id"]: r["reason"] for r in _stage(full, "dispatch")["stopped"]}
        n_scoped = {r["id"]: r["reason"] for r in _stage(scoped, "dispatch")["stopped"]}
        check(f"{tag}: queue scope calls it a ghost, batch scope never read it",
              (n_full.get("n-gone"), n_scoped.get("n-gone")), ("dispatch:ghost_entry", "dispatch:not_in_batch"))
        check(f"{tag}: the batch's own deleted record is a ghost in both",
              (n_full.get("p-gone"), n_scoped.get("p-gone")), ("dispatch:ghost_entry", "dispatch:ghost_entry"))
        check(f"{tag}: every queue entry still arrives in both",
              _stage(scoped, "dispatch")["arrived"], _stage(full, "dispatch")["arrived"])
        check(f"{tag}: scope is on the report", (full["scope"], scoped["scope"]), ("queue", "batch"))
        people_reads_full = [ids for k, o, ids in a_full.batches if k == "by_ids" and o == "people"]
        people_reads_scoped = [ids for k, o, ids in a_scoped.batches if k == "by_ids" and o == "people"]
        check(f"{tag}: queue scope loads every queued person", len(people_reads_full[0]), N_ENTRIES)
        check(f"{tag}: batch scope loads only the batch's queued people (the pick never queued is not read)",
              sorted(people_reads_scoped[0]), sorted(batch_ids - {"p-never"}))
        company_reads = [ids for k, o, ids in a_scoped.batches if k == "by_ids" and o == "companies"]
        check(f"{tag}: batch scope loads only the batch's companies",
              all(not c.startswith("co-n") for c in company_reads[0]), True)


def test_scope_needs_a_batch_and_a_known_value() -> None:
    people, companies, enrollments, membership, routing, camps, li_camps, ghosts = _fixture()
    legacy = {k: v for k, v in routing.items() if k != PEOPLE_KEY}
    rep, attio, _, _ = _run("batch", dry_run=True, routing=legacy)
    check("no people key: batch scope has nothing to scope to, reads the whole queue",
          (rep["scope"], len([i for k, o, i in attio.batches if k == "by_ids" and o == "people"][0])),
          ("queue", N_ENTRIES))
    check("no people key: balanced", rep["balanced"], True)
    empty = dict(routing, **{PEOPLE_KEY: []})
    rep, attio, _, _ = _run("batch", dry_run=True, routing=empty)
    check("empty allowlist: nobody loaded, the whole queue left for later",
          (rep["routed"], rep["not_in_batch"], rep["balanced"],
           [i for k, o, i in attio.batches if k == "by_ids" and o == "people"]), (0, N_ENTRIES, True, [[]]))
    check("the scopes are the two documented values", SCOPES, ("batch", "queue"))
    try:
        _run("everything", dry_run=True)
        check("an unknown scope raises", "no raise", "ValueError")
    except ValueError as e:
        check("an unknown scope raises, naming it", "everything" in str(e), True)


def test_cli_scope_flag() -> None:
    seen: list[dict] = []

    class Spy:
        def __init__(self, attio, provider, *a, **k):
            self.attio, self.instantly = attio, provider

        def execute(self, routing, progress=None, **kw):
            seen.append(kw)
            return {"balanced": True, "unbalanced": [], "preflight": {}, "routed": 0, "pushed": 0}

    attio = _FakeAttio([], [], dry_run=True)
    inst = _FakeInstantly({}, dry_run=True)
    for argv, env, want in (([], {}, None), (["--scope", "queue"], {}, "queue"),
                            (["--scope", "batch"], {}, None), ([], {"DISPATCH_SCOPE": "queue"}, "queue"),
                            (["--scope", "batch"], {"DISPATCH_SCOPE": "queue"}, None)):
        seen.clear()
        with _env_without("SENDING_PROVIDER", "DISPATCH_SCOPE"), _json_file({}) as path, \
                _swap(dispatch, Attio=_attio_class(attio), Instantly=lambda *a, **k: inst, Dispatcher=Spy), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            os.environ.update(env)
            try:
                dispatch.main(["execute", path] + argv)
            finally:
                for k in env:
                    os.environ.pop(k, None)
        check(f"CLI {argv} env {env}: scope passed only off the default", seen[0].get("scope"), want)


class _Provider(_FakeInstantly):
    """An email provider with a lead cap and analytics, counting analytics reads."""

    def __init__(self, *a, name="smartlead", reports_invitations=None, throttled=None, rl=None, **kw):
        super().__init__(*a, **kw)
        self.name = name
        self.analytics_reads = 0
        if reports_invitations is not None:
            self.reports_invitations = reports_invitations
        if throttled is not None:
            self.throttled = throttled
        if rl is not None:
            self.ratelimit_min_remaining = rl

    def lead_cap(self, incoming):
        return {"held": 0, "incoming": incoming, "limit": 30000, "free": 30000, "would_be": incoming,
                "over": False}

    def analytics(self):
        self.analytics_reads += 1
        return [{"campaign_id": "cid-a", "leads_count": 3}]


def _one_person_run(provider, *, report_dir=None):
    people = [_person("p-1", "Pat", "One", "p1@x.example", company="co-1")]
    companies = [_company("co-1")]
    key = segment_key(people[0], companies[0])[0]
    camps = {"cid-a": _campaign(id="cid-a")}
    provider._campaigns = camps
    attio = _FakeAttio(people, companies, dry_run=True)
    return Dispatcher(attio, provider, icp=_ICP).execute(
        {key: ["cid-a"], PEOPLE_KEY: ["p-1"]}, write_run_report=report_dir is not None,
        report_dir=report_dir)


def test_invitations_read_skipped_for_an_email_provider() -> None:
    p = _Provider({}, reports_invitations=False)
    rep = _one_person_run(p)
    check("reports_invitations False: analytics never read (the lead cap has its own read)",
          p.analytics_reads, 0)
    check("reports_invitations False: the note says why", rep.get("invitations_sent_note"),
          "smartlead: email provider, no invitations count (not read)")
    check("reports_invitations False: invitations_sent 0", rep["invitations_sent"], 0)
    p = _Provider({})
    _one_person_run(p)
    check("a provider that does not say: analytics read as before", p.analytics_reads, 1)
    p = _Provider({}, reports_invitations=True)
    _one_person_run(p)
    check("reports_invitations True: analytics read as before (the off switch)", p.analytics_reads, 1)
    from .smartlead import SmartleadProvider
    check("SmartleadProvider says it has no invitations count", SmartleadProvider.reports_invitations, False)


def test_throttle_facts_reach_the_report() -> None:
    with tempfile.TemporaryDirectory() as d:
        p = _Provider({}, throttled=3, rl=118, reports_invitations=False)
        rep = _one_person_run(p, report_dir=d)
        check("throttled per provider name", rep["throttled"], {"smartlead": 3})
        check("lowest rate-limit headroom per provider name", rep["ratelimit_min_remaining"], {"smartlead": 118})
        with open(rep["run_report"]) as f:
            body = json.load(f)["report"]
        check("both persisted in the run report",
              (body.get("throttled"), body.get("ratelimit_min_remaining"), body.get("scope")),
              ({"smartlead": 3}, {"smartlead": 118}, "batch"))
    rep = _one_person_run(_Provider({}, name="plain"))
    check("a provider that keeps no counts: absent, not invented",
          (rep["throttled"], rep["ratelimit_min_remaining"]), ({}, {}))


# ------------------------------------- batch identity (F15.13, F15.14, F24.1)

def test_batch_flag_and_archive_refusals_before_attio() -> None:
    """F15.13 / F24.1: `dispatch execute` refuses, before Attio is built
    or Smartlead is read: an archived `--batch` (any routing), a routing
    with per-lead picks and no `--batch`, and a per-lead routing whose batch
    has no complete applied review report (F23.11)."""
    from . import report as report_mod
    from . import sales_send as ss
    from .attio import Attio

    built: list[str] = []
    seen: list[dict] = []

    class RecordingAttio:
        record_id = staticmethod(Attio.record_id)
        value = staticmethod(Attio.value)
        options = staticmethod(Attio.options)

        def __new__(cls, *a, **k):
            built.append("Attio")
            return _FakeAttio([], [], dry_run=True)

    def provider(*a, **k):
        built.append("provider")
        return _FakeInstantly({}, dry_run=True)

    class Spy:
        def __init__(self, attio, provider_, *a, **k):
            self.attio, self.instantly = attio, provider_

        def execute(self, routing, progress=None, **kw):
            seen.append(kw)
            return {"balanced": True, "unbalanced": [], "preflight": {}, "routed": 0, "pushed": 0}

    per_lead = {"k-mag": {"campaigns": ["c-mag"], "require": [],
                          "require_by_campaign": {"c-mag": list(ss.PER_LEAD_VARS)}},
                PEOPLE_KEY: ["pa"]}
    plain = {"k-pod": {"campaigns": ["c-pod"], "require": ["firstName", "outreach_hook"]},
             PEOPLE_KEY: ["pb"]}
    arch_b, fresh_b, partial_b, missing_b = "cursor-oct23a-b1", "loop-oct27-b1", "loop-oct27-b2", "loop-oct27-b3"
    with tempfile.TemporaryDirectory() as tmp:
        arch = os.path.join(tmp, "archived-batches.json")
        with open(arch, "w") as f:
            json.dump({arch_b: "retired 2026-10-26"}, f)
        runs = os.path.join(tmp, "ingest")
        os.makedirs(runs)
        for b, partial in ((fresh_b, False), (partial_b, True)):
            with open(os.path.join(runs, f"2026-10-27-{b}-review.json"), "w") as f:
                json.dump({"applied": True, "started": "2026-10-27T09:00:00Z", "partial": partial,
                           "report": {"review": {"renders": [{"record_id": "pa"}]}}}, f)

        def run(routing, argv):
            built.clear()
            seen.clear()
            out = io.StringIO()
            with _env_without("SENDING_PROVIDER", "DISPATCH_SCOPE"), _json_file(routing) as path, \
                    _swap(ss, ARCHIVE_PATH=arch), _swap(report_mod, RUNS_DIR=tmp), \
                    _swap(dispatch, Attio=RecordingAttio, Instantly=provider, Dispatcher=Spy), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = dispatch.main(["execute", path] + argv)
            return code, out.getvalue()

        code, out = run(per_lead, [])
        check("F15.13: per-lead picks and no --batch: REFUSED, exit 2, before Attio is built",
              (code, out.strip(), built), (2, "REFUSED: routing has per-lead picks: pass --batch", []))
        code, out = run(per_lead, ["--batch", arch_b])
        check("F24.1: archived batch refused before Attio is built",
              (code, out.strip(), built),
              (2, f"REFUSED: {arch_b} is archived (retired 2026-10-26); nothing read or sent", []))
        code, out = run(plain, ["--batch", arch_b, "--apply"])
        check("F24.1: an archived batch is refused whatever its routing (content picks too)",
              (code, out.strip().startswith(f"REFUSED: {arch_b} is archived"), built, seen), (2, True, [], []))
        for b, why in ((missing_b, "missing"), (partial_b, "partial")):
            code, out = run(per_lead, ["--batch", b])
            check(f"F23.11: per-lead picks and a {why} review report: REFUSED, exit 2, before Attio",
                  (code, out.strip(), built), (2, ss.REVIEW_REFUSAL.format(batch=b), []))
        code, out = run(per_lead, ["--batch", fresh_b, "--label", f"{fresh_b}-dispatch"])
        check("a complete review report: dispatch runs and execute gets the batch",
              (code, [kw.get("batch") for kw in seen], [kw.get("label") for kw in seen]),
              (0, [fresh_b], [f"{fresh_b}-dispatch"]))
        code, out = run(plain, [])
        check("no per-lead picks and no --batch: runs as today (no batch kwarg)",
              (code, seen, "REFUSED" in out), (0, [{"label": "dispatch"}], False))

    # per_lead_hold with batch != send_vars _batch -> push:per_lead_stale.
    person = _person("pa", "Pat", "A", "pa@x.example", company="co-pa", hook=None,
                     hook_status="approved")
    sv = {"_campaign": "sales/Leasing/L4/C-suite/11-250/magnet", "_hook_id": "H90",
          "_magnet_id": "90", "_config_version": "oc-1", "_batch": "loop-oct20-b1",
          "subject_1": "s", "email_1": "b", "email_2": "two is fine here.", "email_3": "three too."}
    hold = ss.per_lead_hold(person, sv, sv["_campaign"], batch=fresh_b, rendered_ids={"pa"})
    check("F15.13: per_lead_hold with batch != send_vars _batch gives push:per_lead_stale",
          hold[0] if hold else None, "push:per_lead_stale")


def test_never_sent_enrollment_never_blocks_a_repush() -> None:
    """F15.14: a person whose only enrollment in campaign C is `Never sent`
    is pushed into C again (never dequeued as already_enrolled); a `Sent`
    (live) enrollment in C still holds push:already_enrolled; a Never sent
    row adds no use-case token."""
    people = [_person("p-ns", "Pat", "Ns", "ns@x.example", company="co-ns"),
              _person("p-live", "Pat", "Live", "live@x.example", company="co-live")]
    companies = [_company("co-ns"), _company("co-live")]
    camps = {"cid-a": _campaign(id="cid-a", name="Sales/l4/owner/11-250/uc-one")}

    def enr(pid, outcome, name="Sales/l4/owner/11-250/uc-one"):
        # The live row carries the campaign's earlier name (a rename), so the
        # use-case rule does not stop it first and the id rule shows.
        return {"id": {"record_id": f"enr-{pid}"}, "values": {
            "person": [{"target_record_id": pid}],
            "campaign_name": [{"value": name}],
            "instantly_campaign_id": [{"value": "cid-a"}],
            "outcome": [{"option": {"title": outcome}}]}}

    attio = _FakeAttio(people, companies, [enr("p-ns", "Never sent"), enr("p-live", "Active", "Sales/l4/owner/11-250/uc-renamed")],
                       dry_run=False)
    email = _FakeInstantly(camps, dry_run=False)
    key = segment_key(people[0], companies[0])[0]
    routing = {key: ["cid-a"], PEOPLE_KEY: ["p-ns", "p-live"],
               PERSON_CAMPAIGN_KEY: {"p-ns": "cid-a", "p-live": "cid-a"}}
    d = Dispatcher(attio, email, icp=_ICP)
    h = d._history({"p-ns", "p-live"})
    check("F15.14: a Never sent row adds no campaign id and no use-case token",
          (h["p-ns"]["campaign_ids"], h["p-ns"]["tokens"]), (set(), set()))
    check("F15.14: a live row still counts", (h["p-live"]["campaign_ids"], h["p-live"]["tokens"]),
          ({"cid-a"}, {"uc-renamed"}))
    report = d.execute(routing, write_run_report=False)
    stops = {r["id"]: r["reason"] for st in report["ledger"] for r in st.get("stopped") or []}
    pushed = sorted(e for k, e in email.log if k == "add_lead")
    check("F15.14: the Never sent person is pushed into C again; the live one is already_enrolled",
          (pushed, stops.get("p-ns"), stops.get("p-live")),
          (["ns@x.example"], None, "push:already_enrolled"))
    check("F15.14: the Never sent person was enrolled anew, not dequeued as already enrolled",
          ("p-ns" in attio.created, report["already_enrolled"]), (True, 1))


TESTS = (
    test_batch_flag_and_archive_refusals_before_attio,
    test_never_sent_enrollment_never_blocks_a_repush,
    test_batch_scope_routes_exactly_like_the_full_read,
    test_scope_needs_a_batch_and_a_known_value,
    test_cli_scope_flag,
    test_invitations_read_skipped_for_an_email_provider,
    test_throttle_facts_reach_the_report,
)


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} dispatch scope tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
