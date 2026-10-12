"""`--max-push` / `Dispatcher.execute(..., max_push=N)` — the 2026-09-16
"Pilot plan" cap (decisions.md). Kept OUT of test_ingest.py (4,700 lines
already) as its own one-entry-point module, run alongside it, never inside
it. Imports the shared fakes from test_ingest.py rather than redefining
them — importing that module is safe: its tests only run under its own
`if __name__ == "__main__"` guard, never at import time.

Ordering rule under test (dispatch.py's `execute` docstring, "Order"
section): the first N by the routing file's own `people` list order when a
batch allowlist is in use, else `sweep()`'s own return order — ranked once
over the WHOLE run's push candidates, never per segment.
"""

from __future__ import annotations

import sys

from .dispatch import (CHANNELS_KEY, PEOPLE_KEY, PERSON_CAMPAIGN_KEY, PERSON_CHANNEL_KEY, Dispatcher,
                       normalize_routing, segment_key)
from .test_ingest import (_ICP, _FakeAttio, _FakeInstantly, _FakeUnipile, _campaign,
                          _company, _li_campaign, _person)
from .test_run_isolation import isolated_runs, real_runs_snapshot

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _stage(report: dict, name: str) -> dict:
    return next(s for s in report["ledger"] if s["name"] == name)


# ------------------------------------------------------------------ fixture
#
# Three segments (varied by seniority, since segment_key is niche / sub_niche
# / employee_range / seniority / role_type / outreach_track and everything
# else here is held constant), one campaign each, ten people each, thirty
# people total, one company per person so preflight's one-per-company/account
# rules never hold anyone. Built once and reused (with per-case hook_status
# overrides) so every case ranks the identical thirty people the identical
# way: A0..A9, then B0..B9, then A6..A9/B4..B9/C0..C9 style interleavings are
# avoided in favour of one fixed, documented sweep order below.
#
# Sweep order (this is the rank the cap sorts by, since none of these cases
# pass a `people` allowlist): A0-A5, B0-B3, A6-A9, B4-B9, C0-C9.
# First 10 by that order = A0-A5 (6) + B0-B3 (4).

_SEGMENTS = (
    ("A", "Owner/Founder", "cid-a", 0),   # Draft
    ("B", "VP", "cid-b", 1),              # Active
    ("C", "Director", "cid-c", 0),        # Draft
)


def _build(*, hook_overrides: dict[str, str] | None = None):
    """Returns (people_in_sweep_order, companies, routing, campaigns_by_id,
    seg_key_by_label). `hook_overrides` maps a person id to a `hook_status`
    override (used by the gate case to hold specific people at preflight)."""
    hook_overrides = hook_overrides or {}
    companies: dict[str, dict] = {}
    people_by_label: dict[str, list[dict]] = {}
    seg_key_by_label: dict[str, str] = {}
    campaigns: dict[str, dict] = {}

    for label, seniority, cid, status in _SEGMENTS:
        campaigns[cid] = _campaign(id=cid, status=status, name=f"seg-{label}/{cid}")
        rows = []
        for i in range(10):
            pid = f"p-{label}{i}"
            co_id = f"co-{label}{i}"
            co = _company(co_id, name=f"Co {label}{i}")
            companies[co_id] = co
            kw = {}
            if pid in hook_overrides:
                kw["hook_status"] = hook_overrides[pid]
            # "Pat", never the bare label: a one-letter first name is held
            # (preflight:no_first_name, 2026-10-12).
            p = _person(pid, "Pat", str(i), f"{pid}@x.example",
                       company=co_id, seniority=seniority, **kw)
            rows.append(p)
        people_by_label[label] = rows
        seg_key_by_label[label] = segment_key(rows[0], companies[f"co-{label}0"])[0]

    # Fixed sweep order, per the docstring above.
    order = (people_by_label["A"][0:6] + people_by_label["B"][0:4]
            + people_by_label["A"][6:10] + people_by_label["B"][4:10]
            + people_by_label["C"])
    check("fixture: thirty people, no duplicates",
          len(order), len({p["id"]["record_id"] for p in order}))

    routing = {seg_key_by_label[label]: [cid] for label, _, cid, _ in _SEGMENTS}
    return order, list(companies.values()), routing, campaigns, seg_key_by_label


def _run(order, companies, routing, campaigns, *, max_push, dry_run=False):
    log: list = []
    attio = _FakeAttio(order, companies, [], dry_run=dry_run, log=log)
    inst = _FakeInstantly(campaigns, dry_run=dry_run)
    report = Dispatcher(attio, inst, icp=_ICP).execute(
        routing, write_run_report=False, max_push=max_push)
    return report, attio, inst


def _assert_balanced(label_prefix: str, report: dict) -> None:
    check(f"{label_prefix}: balanced", report["balanced"], True)
    check(f"{label_prefix}: nothing unbalanced", report["unbalanced"], [])


# --------------------------------------------------------- (a) cap 10 of 30

def test_dispatch_max_push_cap() -> None:
    order, companies, routing, campaigns, _ = _build()
    report, attio, inst = _run(order, companies, routing, campaigns, max_push=10)

    _assert_balanced("cap10", report)
    check("cap10: max_push echoed", report["max_push"], 10)
    check("cap10: capped is 20", report["capped"], 20)
    check("cap10: routed is 10", report["routed"], 10)
    check("cap10: pushed is 10", report["pushed"], 10)

    push_stage = _stage(report, "push")
    check("cap10: push arrived all 30", push_stage["arrived"], 30)
    check("cap10: push passed exactly 10", push_stage["passed"], 10)
    stopped_pilot = [r["id"] for r in push_stage["stopped"] if r["reason"] == "dispatch:pilot_cap"]
    check("cap10: 20 stopped dispatch:pilot_cap", len(stopped_pilot), 20)

    # First 10 by sweep order = A0-A5 (6) + B0-B3 (4) (see _build's docstring).
    # `attio.log`'s ("create", pid) entries are the ground truth for who was
    # actually enrolled (`Stage.to_dict()` only carries counts, not passed
    # ids) — a real (non-dry) run logs exactly one create per person pushed.
    want_pushed = {f"p-A{i}" for i in range(6)} | {f"p-B{i}" for i in range(4)}
    actually_pushed = {pid for (kind, pid) in attio.log if kind == "create"}
    check("cap10: exactly the first ten (by sweep order) were enrolled",
          actually_pushed, want_pushed)

    # needs_activation: cid-a is Draft and received 6 of the 10 -> named.
    # cid-b is Active (never named regardless of pushes). cid-c is Draft but
    # received none of the 10 (all 10 of its candidates were capped) -> not
    # named. This is the load-bearing check for "only campaigns that
    # received one of the ten".
    check("cap10: needs_activation names only the draft campaign that was pushed into",
          report["needs_activation"],
          [{"campaign_id": "cid-a", "name": "seg-A/cid-a", "pushed": 6, "channel": "Email"}])


# --------------------------------------------------------- (b) cap 50 of 30

def test_dispatch_max_push_cap_above_population() -> None:
    order, companies, routing, campaigns, _ = _build()
    report, attio, inst = _run(order, companies, routing, campaigns, max_push=50)

    _assert_balanced("cap50", report)
    check("cap50: max_push echoed", report["max_push"], 50)
    check("cap50: capped is 0", report["capped"], 0)
    check("cap50: routed is 30", report["routed"], 30)
    check("cap50: pushed is 30", report["pushed"], 30)
    push_stage = _stage(report, "push")
    check("cap50: nobody stopped dispatch:pilot_cap",
          [r for r in push_stage["stopped"] if r["reason"] == "dispatch:pilot_cap"], [])


# ------------------------------------------- (c) cap 10 with a gate ahead of it

def test_dispatch_max_push_cap_with_gate() -> None:
    # Hold 5 of the first 15 (by sweep order) at preflight via
    # gate:hook_not_approved, chosen so exactly 10 of the first 15 remain
    # push candidates -- the cap should still land on exactly those 10, and
    # the gate stops must not count against `capped`.
    held_ids = {"p-A2", "p-A5", "p-B1", "p-A8", "p-B5"}
    order, companies, routing, campaigns, _ = _build(
        hook_overrides={pid: "rejected" for pid in held_ids})
    report, attio, inst = _run(order, companies, routing, campaigns, max_push=10)

    _assert_balanced("gate+cap10", report)
    check("gate+cap10: max_push echoed", report["max_push"], 10)
    check("gate+cap10: routed is 10", report["routed"], 10)
    # 30 total - 5 held by the gate = 25 push candidates; 10 proceed, 15 capped.
    check("gate+cap10: capped is 15 (gate stops don't count against the cap)",
          report["capped"], 15)

    preflight_stage = _stage(report, "preflight")
    gate_stops = [r["id"] for r in preflight_stage["stopped"]
                 if r["reason"] == "gate:hook_not_approved"]
    check("gate+cap10: exactly the five held land gate:hook_not_approved",
          sorted(gate_stops), sorted(held_ids))

    push_stage = _stage(report, "push")
    check("gate+cap10: push arrived only the 25 non-held candidates",
          push_stage["arrived"], 25)
    check("gate+cap10: push passed exactly 10", push_stage["passed"], 10)
    pilot_stops = {r["id"] for r in push_stage["stopped"] if r["reason"] == "dispatch:pilot_cap"}
    check("gate+cap10: none of the gate-held five are ALSO among the pilot-capped",
          pilot_stops & held_ids, set())
    check("gate+cap10: 15 stopped dispatch:pilot_cap", len(pilot_stops), 15)


# ---------------------------------------------------------------- (d) dry run

def test_dispatch_max_push_cap_dry_run() -> None:
    order, companies, routing, campaigns, _ = _build()
    report, attio, inst = _run(order, companies, routing, campaigns,
                               max_push=10, dry_run=True)

    _assert_balanced("dry+cap10", report)
    check("dry+cap10: max_push echoed", report["max_push"], 10)
    check("dry+cap10: capped is 20 (same as apply)", report["capped"], 20)
    check("dry+cap10: routed is 10 (dry run still counts routed)", report["routed"], 10)
    check("dry+cap10: pushed is 0 in a dry run (provider.dry_run convention)",
          report["pushed"], 0)
    check("dry+cap10: zero Attio writes", attio.log, [])
    check("dry+cap10: zero Attio creates counted", len([r for r in attio.log if r[0] == "create"]), 0)


# --------------------------------------- (e) second, uncapped run picks up the rest
#
# `_FakeAttio`'s DELETE handler (`test_ingest.py`) logs the removal but never
# mutates `self.entries` or `self._records["campaign_enrollments"]` — it has
# no built-in self-heal across two `execute()` calls on the SAME instance.
# Rather than lean on an undocumented fake behaviour, this models the
# self-heal the docstring promises directly: run 1 (30 people, cap 10) on
# its own fake proves the capped 20 got no enrollment write; run 2 uses a
# fresh fake seeded with only those 20 (what the real queue would hold once
# the first run's 10 pushes removed their own entries) and proves an
# uncapped run pushes every one of them, each exactly once.

def test_dispatch_max_push_second_run_picks_up_capped() -> None:
    order, companies, routing, campaigns, _ = _build()

    first_report, first_attio, _ = _run(order, companies, routing, campaigns, max_push=10)
    check("second-run fixture: first run pushed 10", first_report["routed"], 10)
    check("second-run fixture: first run capped 20", first_report["capped"], 20)

    capped_ids = ({f"p-A{i}" for i in range(6, 10)}
                 | {f"p-B{i}" for i in range(4, 10)}
                 | {f"p-C{i}" for i in range(10)})
    check("second-run fixture: capped is the thirty minus the first ten by sweep order",
          capped_ids, {p["id"]["record_id"] for p in order}
          - ({f"p-A{i}" for i in range(6)} | {f"p-B{i}" for i in range(4)}))
    created_in_first_run = {pid for (kind, pid) in first_attio.log if kind == "create"}
    check("second-run fixture: no enrollment was created for any capped person "
         "by the capped run",
          created_in_first_run & capped_ids, set())

    # Run 2: a fresh fake holding only the 20 capped people (the queue after
    # the first run's self-heal), same routing, no cap.
    capped_people = [p for p in order if p["id"]["record_id"] in capped_ids]
    capped_companies = [c for c in companies if c["id"]["record_id"]
                       in {(p.get("values") or {}).get("company", [{}])[0]
                           .get("target_record_id") for p in capped_people}]
    second_report, second_attio, _ = _run(
        capped_people, capped_companies, routing, campaigns, max_push=None)
    check("second-run: all 20 previously-capped people now pushed",
          second_report["routed"], 20)
    check("second-run: nothing capped this time (no cap given)", second_report["capped"], 0)
    check("second-run: max_push is None (no cap)", second_report["max_push"], None)
    created_in_second_run = [pid for (kind, pid) in second_attio.log if kind == "create"]
    check("second-run: each of the 20 enrolled exactly once, no duplicates",
          sorted(created_in_second_run), sorted(capped_ids))


# ------------------------------------------ (f) WPL2: the cap spans channels
#
# decisions.md 2026-09-16 "Pilot plan" + 11-linkedin-heyreach.md: the cap is
# a property of the RUN, never of a channel — two segments, one Email
# (cid-a) and one LinkedIn (cid-b), ranked together by the routing file's
# own `people` order (5 Email people, then 5 LinkedIn people). A cap of 6
# must let all 5 Email people through AND the first LinkedIn person, never
# stopping at the channel boundary. The LinkedIn side runs through the
# LinkedIn engine provider (`_FakeUnipile`), so every LinkedIn person also
# clears the render and country gates on the way (a US state on file).

def test_dispatch_max_push_cap_spans_channels() -> None:
    companies: list[dict] = []
    people_email: list[dict] = []
    people_li: list[dict] = []
    for i in range(5):
        co = _company(f"co-cap-a{i}", name=f"Cap Co A{i}")
        companies.append(co)
        people_email.append(_person(f"p-cap-a{i}", "Pat", str(i), f"p-cap-a{i}@x.example",
                                    company=f"co-cap-a{i}"))
    for i in range(5):
        co = _company(f"co-cap-b{i}", name=f"Cap Co B{i}")
        companies.append(co)
        people_li.append(_person(f"p-cap-b{i}", "Pat", str(i), f"p-cap-b{i}@x.example",
                                 company=f"co-cap-b{i}", seniority="VP",
                                 linkedin=f"https://www.linkedin.com/in/cap-b{i}",
                                 location=("WA", "US")))

    key_email = segment_key(people_email[0], companies[0])[0]
    key_li = segment_key(people_li[0], companies[5])[0]
    check("cross-channel cap fixture: the two segments are distinct",
          key_email != key_li, True)

    email_campaign = _campaign(id="cid-cap-a", name="seg-cap-A/cid-cap-a")
    li_campaign = _li_campaign("cid-cap-b", "li/podcast/L4/Owner/no-note")

    order = ([p["id"]["record_id"] for p in people_email]
            + [p["id"]["record_id"] for p in people_li])
    routing = {
        key_email: ["cid-cap-a"], key_li: ["cid-cap-b"],
        CHANNELS_KEY: {"cid-cap-a": "Email", "cid-cap-b": "LinkedIn"},
        PERSON_CHANNEL_KEY: {p["id"]["record_id"]: "LinkedIn" for p in people_li},
        PEOPLE_KEY: order,
    }
    attio = _FakeAttio(people_email + people_li, companies, [], dry_run=False)
    email_provider = _FakeInstantly({"cid-cap-a": email_campaign}, membership={}, dry_run=False)
    li_provider = _FakeUnipile({"cid-cap-b": li_campaign}, membership={}, dry_run=False)
    report = Dispatcher(attio, email_provider, icp=_ICP, linkedin_provider=li_provider).execute(
        routing, write_run_report=False, max_push=6)

    _assert_balanced("cross-channel cap", report)
    check("cross-channel cap: 6 routed total, ranked across BOTH channels together",
          report["routed"], 6)
    check("cross-channel cap: 4 capped (the cap is one property of the run)",
          report["capped"], 4)
    check("cross-channel cap: all 5 Email people made it (they rank first)",
          report["by_campaign"].get("cid-cap-a", {}).get("routed"), 5)
    check("cross-channel cap: exactly 1 LinkedIn person made it (the 6th overall)",
          report["by_campaign"].get("cid-cap-b", {}).get("routed"), 1)
    push_stage = _stage(report, "push")
    capped_ids = {r["id"] for r in push_stage["stopped"] if r["reason"] == "dispatch:pilot_cap"}
    check("cross-channel cap: every capped id is a LinkedIn person (B1..B4)",
          capped_ids, {f"p-cap-b{i}" for i in range(1, 5)})


# ----------------------------------------- person_campaign (2026-10-05 integration)

def _shared_segment(n: int = 4):
    """`n` people in ONE segment (same seniority, one company each) and two
    Draft campaigns the planner routed into it, as the allocator does when
    two Share % rows' picks share a dispatch segment key."""
    companies, people = [], []
    for i in range(n):
        co = _company(f"co-S{i}", name=f"Co S{i}")
        companies.append(co)
        people.append(_person(f"p-S{i}", "Pat", str(i), f"p-S{i}@x.example",
                              company=f"co-S{i}", seniority="Owner/Founder"))
    key = segment_key(people[0], companies[0])[0]
    campaigns = {
        "cid-x": _campaign(id="cid-x", status=0, name="seg-S/x/sales-pitch"),
        "cid-y": _campaign(id="cid-y", status=0, name="seg-S/y/podcast-invite"),
    }
    return people, companies, key, campaigns


def _pushed_by_campaign(report: dict) -> dict:
    return {e["campaign_id"]: e["pushed"] for e in report["needs_activation"]}


def test_dispatch_person_campaign_keeps_the_allocators_choice() -> None:
    """I2 regression: the planner pinned all four people to cid-x. Before
    `person_campaign`, `assign()` split the shared segment 2/2 over cid-x
    and cid-y, losing the Share % choice (C6: exactly one campaign per pick)."""
    people, companies, key, campaigns = _shared_segment()
    ids = [p["id"]["record_id"] for p in people]
    routing = {key: {"campaigns": ["cid-x", "cid-y"], "require": ["firstName"],
                     "require_by_campaign": {"cid-x": ["firstName"], "cid-y": ["firstName"]}},
               PEOPLE_KEY: ids, PERSON_CAMPAIGN_KEY: {rid: "cid-x" for rid in ids}}
    report, _attio, _inst = _run(people, companies, routing, campaigns, max_push=None)
    _assert_balanced("person_campaign", report)
    check("person_campaign: all four go to their planner campaign",
          _pushed_by_campaign(report), {"cid-x": 4})
    check("person_campaign: reserved key is never a segment",
          list(normalize_routing(routing)), [key])


def test_dispatch_without_person_campaign_keeps_the_even_split() -> None:
    """Fallback: an old routing.json with no `person_campaign` key splits the
    segment evenly over its ids, exactly as before."""
    people, companies, key, campaigns = _shared_segment()
    routing = {key: {"campaigns": ["cid-x", "cid-y"], "require": []},
               PEOPLE_KEY: [p["id"]["record_id"] for p in people]}
    report, _attio, _inst = _run(people, companies, routing, campaigns, max_push=None)
    _assert_balanced("no person_campaign", report)
    check("no person_campaign: even split", _pushed_by_campaign(report), {"cid-x": 2, "cid-y": 2})


def test_dispatch_person_campaign_not_live_is_held_not_rerouted() -> None:
    """A person pinned to a campaign that failed the campaign gate is never
    re-routed to the segment's other (live) campaign."""
    people, companies, key, campaigns = _shared_segment()
    campaigns["cid-y"]["bcc_list"] = []          # fails the campaign gate
    ids = [p["id"]["record_id"] for p in people]
    pins = {rid: "cid-x" for rid in ids}
    pins["p-S0"] = "cid-y"
    routing = {key: {"campaigns": ["cid-x", "cid-y"], "require": []},
               PEOPLE_KEY: ids, PERSON_CAMPAIGN_KEY: pins}
    report, _attio, _inst = _run(people, companies, routing, campaigns, max_push=None)
    _assert_balanced("pinned to a failed campaign", report)
    check("pinned to a failed campaign: the other three go to cid-x",
          _pushed_by_campaign(report), {"cid-x": 3})
    route = _stage(report, "route")
    check("pinned to a failed campaign: p-S0 stops route:campaign_failed_preflight",
          [(r["id"], r["reason"]) for r in route["stopped"]],
          [("p-S0", "route:campaign_failed_preflight")])


def test_required_for_reads_the_campaigns_own_vars() -> None:
    """`require_by_campaign` keeps a sales row's people off a podcast row's
    `outreach_hook` when both share a segment; absent, `require` applies."""
    from .dispatch import required_for
    entry = {"campaigns": ["cid-x", "cid-y"], "require": ["firstName", "outreach_hook"],
             "require_by_campaign": {"cid-x": ["firstName"], "cid-y": ["firstName", "outreach_hook"]}}
    check("required_for: per-campaign vars", required_for(entry, "cid-x", {}), ["firstName"])
    check("required_for: old entry falls back to require",
          required_for({"campaigns": ["cid-x"], "require": ["companyName"]}, "cid-x", {}),
          ["companyName"])


TESTS = (
    test_dispatch_max_push_cap,
    test_dispatch_max_push_cap_above_population,
    test_dispatch_max_push_cap_with_gate,
    test_dispatch_max_push_cap_dry_run,
    test_dispatch_max_push_second_run_picks_up_capped,
    test_dispatch_max_push_cap_spans_channels,
    test_dispatch_person_campaign_keeps_the_allocators_choice,
    test_dispatch_without_person_campaign_keeps_the_even_split,
    test_dispatch_person_campaign_not_live_is_held_not_rerouted,
    test_required_for_reads_the_campaigns_own_vars,
)


def main() -> int:
    # Every `execute()` call above already passes `write_run_report=False`,
    # so this suite writes nothing today — `isolated_runs()` plus the guard
    # below are defense-in-depth, so a future case added to this file
    # without that flag fails loud here instead of leaking a real
    # `tools/ingest/runs/<date>-dispatch[-N].json` file.
    _before_runs = real_runs_snapshot()
    with isolated_runs():
        for fn in TESTS:
            try:
                fn()
            except Exception as e:  # noqa: BLE001 - a raise here must still show as one failure
                FAILURES.append(f"{fn.__name__} raised {e.__class__.__name__}: {e}")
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
    print("all dispatch cap tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
