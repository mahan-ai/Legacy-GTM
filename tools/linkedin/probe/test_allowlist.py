"""
Tests for `tools/linkedin/probe/allowlist.py` (WPU3b unit "U1: allow-list,
budgets and the urllib seam"). Runnable as
`python3 -m tools.linkedin.probe.test_allowlist`, Python 3.14 standard
library only — no pytest, matching this tool's plain script-with-asserts
convention (`tools/linkedin/test_reasons.py`, `tools/linkedin/probe/test_taxonomy.py`).

No network. `Budgets.from_runs` is the only I/O this module does, and every
check that exercises it points `from_runs` at a `TemporaryDirectory` built
in this file — never at the repo's real `tools/linkedin/runs/`, which may
carry real prior WPU3b spend depending on what has actually run.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from tools.linkedin.probe import allowlist as al


def check_recipients_are_the_two_named_accept_accounts(passed: list[str]) -> None:
    """Luka named the controlled recipients on 2026-09-18 13:15 (decisions.md):
    two accept-cohort accounts, no withdraw-only target. Every entry is one we
    own, carries an owner, and starts with provider_id unresolved."""
    idents = tuple(r.public_identifier for r in al.RECIPIENTS)
    assert idents == ("iyadbugaighis", "lukaeric", "filip-kocanovic"), idents
    assert len(al.accept_cohort()) == 2
    assert all(r.role in ("accept", "withdraw_only") and r.owner and r.provider_id is None
               for r in al.RECIPIENTS)
    assert [r.public_identifier for r in al.RECIPIENTS if r.role == "withdraw_only"] == ["filip-kocanovic"]
    passed.append("PASS: RECIPIENTS holds the two named accept accounts and one named withdraw-only account, provider_id unresolved")


def check_is_allowed_recipient_refuses_everything_when_empty(passed: list[str]) -> None:
    assert al.is_allowed_recipient("anything") is False
    assert al.is_allowed_recipient(al.SEAT_PUBLIC_IDENTIFIER) is False
    assert al.recipient_for("anything") is None
    passed.append("PASS: is_allowed_recipient/recipient_for refuse every identifier while RECIPIENTS is empty")


def check_recipient_for_matches_public_identifier_or_provider_id(passed: list[str]) -> None:
    # Populate a local, throwaway RECIPIENTS tuple for this one check only —
    # never mutate the module's real (deliberately empty) constant for any
    # other check.
    original = al.RECIPIENTS
    try:
        r1 = al.Recipient(label="nairon-test-1", public_identifier="pub-1",
                           owner="luka", role="accept", provider_id="ACoAA111")
        r2 = al.Recipient(label="nairon-test-2", public_identifier="pub-2",
                           owner="mahan", role="withdraw_only")
        al.RECIPIENTS = (r1, r2)
        assert al.recipient_for("pub-1") is r1
        assert al.recipient_for("ACoAA111") is r1
        assert al.recipient_for("pub-2") is r2
        assert al.recipient_for("ACoAA111-does-not-exist") is None
        assert al.is_allowed_recipient("pub-2") is True
        assert al.accept_cohort() == (r1,)
    finally:
        al.RECIPIENTS = original
    passed.append("PASS: recipient_for matches on public_identifier OR provider_id; accept_cohort() filters role=='accept'")


def check_budgets_charge_raises_at_cap_never_at_cap_minus_one(passed: list[str]) -> None:
    budgets = al.Budgets(write={"invitation": 2})
    assert budgets.remaining("invitation") == 2
    budgets.charge("invitation")  # 1 of 2 — must not raise
    assert budgets.remaining("invitation") == 1
    assert budgets.would_exceed("invitation") is False
    budgets.charge("invitation")  # 2 of 2 — must not raise
    assert budgets.remaining("invitation") == 0
    assert budgets.would_exceed("invitation") is True
    try:
        budgets.charge("invitation")  # 3rd charge — must raise
        raise AssertionError("charge() did not raise at the cap")
    except al.BudgetExhausted:
        pass
    # A failed charge never mutates spend — still exactly 2, never 3.
    assert budgets.spent["invitation"] == 2
    passed.append("PASS: Budgets.charge() raises BudgetExhausted exactly at the cap, never at cap-1, and never over-spends on a raise")


def check_budgets_charge_never_rounds_up(passed: list[str]) -> None:
    budgets = al.Budgets(write={"message": 2})
    try:
        budgets.charge("message", 3)  # would exceed 2 in one shot
        raise AssertionError("charging past the cap in one call did not raise")
    except al.BudgetExhausted:
        pass
    assert budgets.spent["message"] == 0
    passed.append("PASS: a single charge() that would exceed the cap raises and spends nothing, never rounds up")


def _write_report(path: Path, spent: dict) -> None:
    # `spent` here is what THAT invocation itself charged -- `spent_this_run`
    # is the field `from_runs` sums (never the cumulative `spent` snapshot;
    # summing that double-counts, the compounding bug fixed 2026-09-18).
    path.write_text(json.dumps({"report": {"budgets": {"spent_this_run": spent}}}))


def check_budgets_from_runs_seeds_from_a_prior_report(passed: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        _write_report(runs_dir / "2026-09-18-wpu3b-part-b.json", {"invitation": 2, "profile": 3})
        budgets = al.Budgets.from_runs(runs_dir)
        assert budgets.spent["invitation"] == 2
        assert budgets.spent["profile"] == 3
        assert budgets.remaining("invitation") == 0
        # A second --apply after this seed must not be able to send two
        # more invitations: the cap is already fully spent.
        try:
            budgets.charge("invitation")
            raise AssertionError("from_runs seeding did not carry over to a second invocation")
        except al.BudgetExhausted:
            pass
    passed.append("PASS: Budgets.from_runs seeds spend from a prior *wpu3b*.json report, enforced across invocations")


def check_budgets_from_runs_sums_multiple_reports(passed: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        _write_report(runs_dir / "2026-09-18-wpu3b-a.json", {"invitation": 1})
        _write_report(runs_dir / "2026-09-18-wpu3b-b.json", {"invitation": 1})
        budgets = al.Budgets.from_runs(runs_dir)
        assert budgets.spent["invitation"] == 2
    passed.append("PASS: Budgets.from_runs sums spend across every *wpu3b*.json report, not just the latest")


def check_budgets_from_runs_ignores_non_wpu3b_reports(passed: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        _write_report(runs_dir / "2026-09-18-wpu3b-a.json", {"invitation": 1})
        _write_report(runs_dir / "2026-09-18-some-other-tool-run.json", {"invitation": 2})
        budgets = al.Budgets.from_runs(runs_dir)
        assert budgets.spent["invitation"] == 1
    passed.append("PASS: Budgets.from_runs only globs *wpu3b*.json, ignoring reports from other runs")


def check_budgets_from_runs_fails_closed_on_a_corrupt_report(passed: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        (runs_dir / "2026-09-18-wpu3b-corrupt.json").write_text("{not valid json")
        budgets = al.Budgets.from_runs(runs_dir)
        # Fail closed: an unreadable report is charged as though it alone
        # spent every kind's full cap, not zero.
        for kind, cap in {**al.READ_BUDGET, **al.WRITE_BUDGET}.items():
            assert budgets.spent[kind] == cap, f"{kind}: expected fail-closed full cap {cap}, got {budgets.spent[kind]}"
            assert budgets.remaining(kind) == 0
        try:
            budgets.charge("invitation")
            raise AssertionError("a corrupt prior report did not fail closed")
        except al.BudgetExhausted:
            pass
    passed.append("PASS: Budgets.from_runs fails closed (full cap, not zero) on a corrupt/unreadable prior report")


def check_budgets_from_runs_fails_closed_on_wrong_shape(passed: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        (runs_dir / "2026-09-18-wpu3b-wrong-shape.json").write_text(
            json.dumps({"report": {"budgets": {"spent_this_run": "not-a-dict"}}}))
        budgets = al.Budgets.from_runs(runs_dir)
        assert budgets.spent["invitation"] == al.WRITE_BUDGET["invitation"]
    passed.append("PASS: Budgets.from_runs fails closed when report.budgets.spent_this_run is not a dict")


def _write_report_with_calls(path: Path, spent: dict, calls: list[tuple[str, str]]) -> None:
    """A full-shaped report: a readable `spent_this_run` AND a `report.calls`
    ledger. `calls` is a list of `(row id, outcome)` pairs -- the row id
    matters here, because `_route_not_found_refunds` derives a row's budget
    kind from it (`allowlist.kind_for_call_id`)."""
    path.write_text(json.dumps({
        "report": {
            "budgets": {"spent_this_run": spent},
            "calls": [{"id": rid, "outcome": outcome, "detail": ""} for rid, outcome in calls],
        },
    }))


def check_kind_for_call_id_maps_every_row_id_the_plan_builds(passed: list[str]) -> None:
    """`report.calls` rows carry no budget kind, so the seed derives one
    from the row id. Every id `contract.build_plan` produces must map, or a
    refund would silently not apply to that kind."""
    expected = {
        "read:accounts:1": "accounts_list",
        "read:account:1": "account_get",
        "read:account:2": "account_get",
        "read:profile:1": "profile",
        "read:profile:2": "profile",
        "read:relations:before": "relations",
        "read:relation_requests:before": "relation_requests",
        "read:relation_requests:after": "relation_requests",
        "read:chats:1": "chats",
        "read:chat_messages:1": "chat_messages",
        "read:webhooks:1": "webhooks",
        "write:invitation:note": "invitation",
        "write:invitation:no_note": "invitation",
        "write:withdrawal:1": "withdrawal",
        "write:message:start_chat": "message",
        "write:message:send": "message",
    }
    for call_id, kind in expected.items():
        assert al.kind_for_call_id(call_id) == kind, (call_id, al.kind_for_call_id(call_id))
    # A retired kind (the v2-era webhook delivery-log row) and a malformed id
    # both map to None rather than inventing a kind.
    assert al.kind_for_call_id("read:webhook_conversations:1") is None
    assert al.kind_for_call_id("nonsense") is None
    assert al.kind_for_call_id("") is None
    passed.append("PASS: kind_for_call_id maps every row id build_plan produces to its budget "
                   "kind, and returns None for a retired kind or a malformed id")


def check_route_not_found_rows_are_refunded_from_a_prior_report(passed: list[str]) -> None:
    """Regression lock, run 23 (`2026-09-18-wpu3b-23.json`): a row that
    stopped `probe:route_not_found` never reached LinkedIn.

    Every cap in this file bounds what the probe does to a LinkedIn
    account. `contract.py` charges BEFORE it issues (deliberately -- a crash
    mid-call must not under-count), and then Unipile's own HTTP router
    answered 404 because the route did not exist on our tenant. Run 23 burnt
    `profile` (2), `relations` (1), `relation_requests` (2) and `chats` (1)
    exactly that way on v2 account-in-path routes. Charging those against
    the cap would leave the corrected v1 run with nothing to spend on the
    calls it actually needs to make.

    The refund is per-kind and evidence-only: it comes from that report's
    own `report.calls` rows, never a blanket discount, so a row that
    genuinely spent (`passed`, `probe:api_error`, `probe:indeterminate`)
    stays charged in the same report.
    """
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        _write_report_with_calls(
            runs_dir / "2026-09-18-wpu3b-23.json",
            {"profile": 2, "relations": 1, "relation_requests": 2, "chats": 1, "invitation": 0},
            [("read:profile:1", "probe:route_not_found"),
             ("read:profile:2", "probe:route_not_found"),
             ("read:relations:before", "probe:route_not_found"),
             ("read:relation_requests:before", "probe:route_not_found"),
             ("read:relation_requests:after", "probe:route_not_found"),
             ("read:chats:1", "probe:route_not_found")],
        )
        budgets = al.Budgets.from_runs(runs_dir)
        for kind in ("profile", "relations", "relation_requests", "chats"):
            assert budgets.spent[kind] == 0, (kind, budgets.spent[kind])
            assert budgets.remaining(kind) == budgets.cap[kind], kind
    passed.append("PASS: Budgets.from_runs refunds every probe:route_not_found row from what a "
                   "prior report is charged -- a 404 from Unipile's router never reached LinkedIn")


def check_refund_only_covers_the_rows_that_actually_404d(passed: list[str]) -> None:
    """The other half: the refund is per-row and per-kind, never a blanket
    reset. A report whose `profile` spend came from one 404 AND one real
    passing call keeps the real one charged."""
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        _write_report_with_calls(
            runs_dir / "2026-09-18-wpu3b-mixed.json",
            {"profile": 2, "invitation": 1},
            [("read:profile:1", "probe:route_not_found"),
             ("read:profile:2", "passed"),
             ("write:invitation:note", "passed")],
        )
        budgets = al.Budgets.from_runs(runs_dir)
        assert budgets.spent["profile"] == 1, budgets.spent
        assert budgets.spent["invitation"] == 1, budgets.spent
    passed.append("PASS: the route_not_found refund is per-row and per-kind -- a real passing "
                   "call in the same report stays charged")


def check_refund_never_charges_a_negative_amount(passed: list[str]) -> None:
    """A report can name more 404 rows for a kind than it recorded spend
    for (an older report shape, a row counted under a kind whose spend was
    written elsewhere). The refund clamps at zero rather than handing a
    later run extra budget it never had."""
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        _write_report_with_calls(
            runs_dir / "2026-09-18-wpu3b-overrefund.json",
            {"profile": 1},
            [("read:profile:1", "probe:route_not_found"),
             ("read:profile:2", "probe:route_not_found"),
             ("read:profile:3", "probe:route_not_found")],
        )
        budgets = al.Budgets.from_runs(runs_dir)
        assert budgets.spent["profile"] == 0, budgets.spent
        assert budgets.remaining("profile") == budgets.cap["profile"]
    passed.append("PASS: a refund larger than the recorded spend clamps at zero, never a "
                   "negative charge that would hand a later run free budget")


def check_per_run_only_kinds_and_reconciled_reports_are_unchanged(passed: list[str]) -> None:
    """Both are recent operator decisions on record (loop-ledger.md
    2026-09-18 14:05 and 13:30). Pinned here so a later edit to the seed has
    to change this test deliberately rather than drift them by accident."""
    assert al.PER_RUN_ONLY_KINDS == frozenset({"accounts_list", "account_get"})
    assert al.RECONCILED_REPORTS == {"2026-09-18-wpu3b-part-a.json": {}}
    passed.append("PASS: PER_RUN_ONLY_KINDS and RECONCILED_REPORTS are exactly the operator "
                   "decisions on record, unchanged by the v1 re-route")


def _write_calls_only_report(path: Path, outcomes: list[str]) -> None:
    """A report with NO `report.budgets` key at all (so `from_runs`'s own
    parse of `spent_this_run` fails) but a real `report.calls` list -- the
    shape `_proven_zero_spend` reads its evidence from."""
    path.write_text(json.dumps({
        "report": {"calls": [{"id": f"row-{i}", "outcome": o, "detail": ""}
                              for i, o in enumerate(outcomes)]},
    }))


def check_budgets_from_runs_seeds_zero_when_every_row_proves_no_charge(passed: list[str]) -> None:
    """Review fix, 2026-09-18 ("the budget seed makes WPU3b permanently
    unable to issue a single call"): a report missing `spent_this_run` used
    to be fail-closed at the full cap no matter what its own ledger rows
    say. When every single row in `report.calls` stopped at a gate that
    provably runs BEFORE `budgets.charge()` (dry_run/budget_exhausted/
    not_allowlisted -- never `passed` or a post-charge reason), the report
    could not possibly have spent anything real, and `from_runs` must seed
    zero for it, not a guessed or fail-closed cap -- exactly the shape of
    the real, on-disk `2026-09-18-wpu3b.json` / `-2`..`-5` reports this
    finding was filed against (every one of which only ever stops
    `probe:budget_exhausted`, verified on disk).

    `probe:precondition_missing` is deliberately NOT in this list -- see
    the round-two review fix on `_NO_CHARGE_REASONS` itself: `contract.py`
    emits that exact reason both before AND after a real charge(), so its
    presence proves nothing either way; `check_budgets_from_runs_stays_
    fail_closed_when_precondition_missing_could_be_post_charge` below locks
    that a report carrying it stays fail-closed, exactly like `passed`.
    """
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        _write_calls_only_report(runs_dir / "2026-09-18-wpu3b-dead.json",
                                  ["probe:dry_run", "probe:budget_exhausted",
                                   "probe:not_allowlisted"])
        budgets = al.Budgets.from_runs(runs_dir)
        for kind in budgets.cap:
            assert budgets.spent[kind] == 0, (kind, budgets.spent[kind])
            assert budgets.remaining(kind) == budgets.cap[kind]
    passed.append("PASS: Budgets.from_runs seeds ZERO (not fail-closed) for a report missing "
                   "spent_this_run whose own ledger rows prove no charge() could have run")


def check_budgets_from_runs_stays_fail_closed_when_a_row_could_have_charged(passed: list[str]) -> None:
    """The other half of the same fix: a single row outside the closed
    'never charged' set (here: `passed`, which only happens after a real
    charge) must keep the WHOLE report fail-closed at the full cap -- the
    evidence rule only fires when it can prove the negative for every row,
    never a majority or a guess."""
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        _write_calls_only_report(runs_dir / "2026-09-18-wpu3b-real.json",
                                  ["probe:dry_run", "passed"])
        budgets = al.Budgets.from_runs(runs_dir)
        for kind, cap in {**al.READ_BUDGET, **al.WRITE_BUDGET}.items():
            assert budgets.spent[kind] == cap, (kind, budgets.spent[kind])
    passed.append("PASS: Budgets.from_runs stays fail-closed (full cap) the moment even one row "
                   "could have reached charge() (a 'passed' outcome), never partially trusts a report")


def check_budgets_from_runs_stays_fail_closed_when_precondition_missing_could_be_post_charge(
        passed: list[str]) -> None:
    """Regression lock, review finding 2026-09-18 ("_NO_CHARGE_REASONS
    includes a reason contract.py emits after budgets.charge()"):
    `contract.py` emits `probe:precondition_missing` from at least three
    places strictly AFTER a real `charge()`+`_issue()` already ran (the
    webhook 404 branch, a matched-but-id-less seat account, a 200
    `/accounts` page with no matching account) as well as from gates that
    run strictly BEFORE one (no recipient named, the seat read never
    resolved). One reason string, two meanings that a `calls` row's
    `outcome` field alone cannot distinguish -- so a report carrying it
    must never be read as proof of zero spend, exactly like `passed`."""
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        _write_calls_only_report(runs_dir / "2026-09-18-wpu3b-precondition.json",
                                  ["probe:dry_run", "probe:budget_exhausted",
                                   "probe:not_allowlisted", "probe:precondition_missing"])
        budgets = al.Budgets.from_runs(runs_dir)
        for kind, cap in {**al.READ_BUDGET, **al.WRITE_BUDGET}.items():
            assert budgets.spent[kind] == cap, (kind, budgets.spent[kind])
    passed.append("PASS: Budgets.from_runs stays fail-closed (full cap) on a report carrying "
                   "probe:precondition_missing -- that reason fires both before AND after "
                   "charge(), so it can never prove zero spend on its own")


def check_budgets_from_runs_still_fails_closed_with_no_calls_list_at_all(passed: list[str]) -> None:
    """A report with neither `spent_this_run` NOR a `calls` list to read
    (the real `2026-09-18-wpu3b-part-a.json`'s own shape: a hand-rolled
    pre-Budgets script with entirely different top-level keys) has no
    evidence for `_proven_zero_spend` to read at all, and must stay
    fail-closed exactly as before -- this evidence rule only ever ADDS a
    narrow, provable exception, it never widens the fail-open surface."""
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        (runs_dir / "2026-09-18-wpu3b-legacy-unknown.json").write_text(json.dumps({
            "run": "wpu3b-part-a", "stages": {"reads": {}}, "totals": {"passed": 16},
        }))
        budgets = al.Budgets.from_runs(runs_dir)
        assert budgets.spent["invitation"] == al.WRITE_BUDGET["invitation"]
    passed.append("PASS: Budgets.from_runs still fails closed for a report with no calls list at "
                   "all to read evidence from (part-a's own shape), unchanged by this fix")


def check_remaining_never_goes_negative_even_with_several_bad_reports(passed: list[str]) -> None:
    """Review fix, 2026-09-18: `remaining()` used to return `cap - spent`
    unclamped, so several fail-closed reports on disk (each contributing a
    full cap's worth) produced nonsense negative numbers in a persisted
    report's `budgets.remaining` block (verified: -5, -10, -15 on the real
    2026-09-18-wpu3b-10.json). A kind is either exhausted or it isn't."""
    with tempfile.TemporaryDirectory() as tmp:
        runs_dir = Path(tmp)
        for i in range(3):
            (runs_dir / f"2026-09-18-wpu3b-corrupt-{i}.json").write_text("{not valid json")
        budgets = al.Budgets.from_runs(runs_dir)
        for kind in budgets.cap:
            assert budgets.spent[kind] == 3 * budgets.cap[kind], "spent itself stays informational/uncapped"
            assert budgets.remaining(kind) == 0, "but remaining() must clamp at zero, never go negative"
    passed.append("PASS: Budgets.remaining() clamps at zero even when several fail-closed reports "
                   "push cumulative spent past the cap several times over")


def check_budgets_from_runs_missing_dir_is_a_clean_zero_start(passed: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        missing = Path(tmp) / "does-not-exist"
        budgets = al.Budgets.from_runs(missing)
        assert all(v == 0 for v in budgets.spent.values())
    passed.append("PASS: Budgets.from_runs against a missing runs directory starts at zero spend, not an error")


def check_budgets_to_dict_shape(passed: list[str]) -> None:
    budgets = al.Budgets(read={"profile": 6}, write={"invitation": 2}, spent={"profile": 1})
    as_dict = budgets.to_dict()
    assert as_dict == {
        "cap": {"profile": 6, "invitation": 2},
        "spent": {"profile": 1, "invitation": 0},
        "spent_this_run": {"profile": 0, "invitation": 0},
        "remaining": {"profile": 5, "invitation": 2},
    }
    passed.append("PASS: Budgets.to_dict() returns {cap, spent, spent_this_run, remaining} exactly, "
                   "seeded spend counted in `spent` but not yet in `spent_this_run`")


def check_spent_this_run_excludes_seeded_spend_never_compounds(passed: list[str]) -> None:
    """Regression lock for the compounding-budget review finding
    (2026-09-18): a report persisting the cumulative `spent` snapshot, then
    `from_runs` re-summing that snapshot across reports, doubled (then
    quadrupled...) every prior run's spend. `spent_this_run` must reflect
    ONLY the charges this instance itself made -- seeded/prior spend counts
    in `spent` (cumulative, informational) but never in `spent_this_run`
    (what `from_runs` sums)."""
    budgets = al.Budgets(write={"invitation": 2}, spent={"invitation": 1})  # seeded from a prior run
    assert budgets.spent["invitation"] == 1
    assert budgets.charged_this_run["invitation"] == 0
    budgets.charge("invitation")  # this run's own, single charge
    d = budgets.to_dict()
    assert d["spent"]["invitation"] == 2, "cumulative spend includes the seed plus this charge"
    assert d["spent_this_run"]["invitation"] == 1, "this run's own spend excludes the seed"
    passed.append("PASS: Budgets.charged_this_run (persisted as spent_this_run) counts only this "
                   "instance's own charge() calls, never the seeded/prior spend -- the fix for "
                   "from_runs' compounding bug")


def check_default_budgets_match_the_prd_ceiling(passed: list[str]) -> None:
    assert al.WRITE_BUDGET == {"invitation": 2, "message": 2, "withdrawal": 1}
    assert al.READ_BUDGET["profile"] == 6
    budgets = al.Budgets()
    assert budgets.cap == {**al.READ_BUDGET, **al.WRITE_BUDGET}
    passed.append("PASS: default Budgets() caps match PRD §10.2 WPU3b (2 invitations, 2 messages, 1 withdrawal, 6 profiles)")


def _live_account_body(identifier: str | None = "mahan-javaheri-b70430173") -> dict:
    im: dict = {"id": "acct-im-1", "username": "mahan", "connection_method": "hosted_auth",
                "organizations": [], "proxy": {"country": "ae"}}
    if identifier is not None:
        im["publicIdentifier"] = identifier
    return {
        "object": "Account", "name": "Mahan Javaheri", "type": "LINKEDIN",
        "created_at": "2026-09-18T00:00:00.000Z", "id": "k199MovC",
        "sources": [{"id": "src-1", "status": "OK"}],
        "connection_params": {"im": im},
    }


def check_assert_seat_accepts_the_live_shape(passed: list[str]) -> None:
    account_id = al.assert_seat(_live_account_body())
    assert account_id == "k199MovC"
    passed.append("PASS: assert_seat() accepts the live account shape and returns its id")


def check_assert_seat_raises_on_different_identifier(passed: list[str]) -> None:
    try:
        al.assert_seat(_live_account_body(identifier="someone-else-123"))
        raise AssertionError("assert_seat() did not raise on a different publicIdentifier")
    except al.SeatMismatch:
        pass
    passed.append("PASS: assert_seat() raises SeatMismatch on a different publicIdentifier")


def check_assert_seat_raises_on_absent_identifier(passed: list[str]) -> None:
    try:
        al.assert_seat(_live_account_body(identifier=None))
        raise AssertionError("assert_seat() did not raise on an absent publicIdentifier")
    except al.SeatMismatch:
        pass
    # Also raises when connection_params/im themselves are entirely absent.
    try:
        al.assert_seat({"object": "Account", "id": "k199MovC"})
        raise AssertionError("assert_seat() did not raise when connection_params is absent")
    except al.SeatMismatch:
        pass
    passed.append("PASS: assert_seat() raises SeatMismatch when publicIdentifier (or its parents) is absent")


def check_assert_seat_raises_on_missing_account_id(passed: list[str]) -> None:
    body = _live_account_body()
    body["id"] = ""
    try:
        al.assert_seat(body)
        raise AssertionError("assert_seat() did not raise on a blank account id")
    except al.SeatMismatch:
        pass
    passed.append("PASS: assert_seat() raises SeatMismatch when the account body carries no usable id")


def check_find_seat_account_scans_the_whole_page_not_just_items_0(passed: list[str]) -> None:
    """Review fix, 2026-09-18 ("the seat pin only inspects items[0] of GET
    /accounts"): the pinned throwaway must be found wherever it sits in the
    page, not only in the first slot -- the workspace holds more than one
    account (decisions.md 2026-09-18 09:49)."""
    other = {"object": "Account", "id": "acct-other",
             "connection_params": {"im": {"publicIdentifier": "mahan-real-seat"}}}
    seat = {"object": "Account", "id": "acct-seat",
            "connection_params": {"im": {"publicIdentifier": al.SEAT_PUBLIC_IDENTIFIER}}}
    assert al.find_seat_account([other, seat]) is seat
    assert al.find_seat_account([seat, other]) is seat
    assert al.find_seat_account([other]) is None
    assert al.find_seat_account([]) is None
    assert al.find_seat_account(None) is None
    assert al.find_seat_account([other, "not-a-dict", seat]) is seat
    passed.append("PASS: find_seat_account() scans every item in a GET /accounts page for the "
                   "pinned publicIdentifier, never assumes it is items[0]")


def check_pinned_seat_constants(passed: list[str]) -> None:
    assert al.SEAT_LABEL == "mahan-throwaway"
    assert al.SEAT_PUBLIC_IDENTIFIER == "mahan-javaheri-b70430173"
    assert al.SEAT_MEMBER_ID == "ACoAACktGYQBv2UDdpsD4LlQpcBat1A9joeG9MY"
    passed.append("PASS: the pinned seat constants match decisions.md 2026-09-18 09:49")


def check_probe_text_constants_kept_verbatim(passed: list[str]) -> None:
    assert al.PROBE_NOTE_TEXT == "Contract validation probe for our own tooling. Ignore."
    assert al.PROBE_MESSAGE_TEXT == "Contract validation probe, ignore. Nairon GTM."
    passed.append("PASS: PROBE_NOTE_TEXT and PROBE_MESSAGE_TEXT are kept verbatim for §5.5's text-equality verifier")


def run() -> list[str]:
    """Every check in this file, run in order. Returns one 'PASS: ...'
    label per check that passed; a failing `assert` raises `AssertionError`
    and stops the run right there, exactly as `test_reasons.py` and
    `test_taxonomy.py` already do it."""
    passed: list[str] = []
    check_recipients_are_the_two_named_accept_accounts(passed)
    check_is_allowed_recipient_refuses_everything_when_empty(passed)
    check_recipient_for_matches_public_identifier_or_provider_id(passed)
    check_budgets_charge_raises_at_cap_never_at_cap_minus_one(passed)
    check_budgets_charge_never_rounds_up(passed)
    check_budgets_from_runs_seeds_from_a_prior_report(passed)
    check_budgets_from_runs_sums_multiple_reports(passed)
    check_budgets_from_runs_ignores_non_wpu3b_reports(passed)
    check_budgets_from_runs_fails_closed_on_a_corrupt_report(passed)
    check_budgets_from_runs_fails_closed_on_wrong_shape(passed)
    check_budgets_from_runs_seeds_zero_when_every_row_proves_no_charge(passed)
    check_budgets_from_runs_stays_fail_closed_when_a_row_could_have_charged(passed)
    check_budgets_from_runs_stays_fail_closed_when_precondition_missing_could_be_post_charge(passed)
    check_budgets_from_runs_still_fails_closed_with_no_calls_list_at_all(passed)
    check_kind_for_call_id_maps_every_row_id_the_plan_builds(passed)
    check_route_not_found_rows_are_refunded_from_a_prior_report(passed)
    check_refund_only_covers_the_rows_that_actually_404d(passed)
    check_refund_never_charges_a_negative_amount(passed)
    check_per_run_only_kinds_and_reconciled_reports_are_unchanged(passed)
    check_remaining_never_goes_negative_even_with_several_bad_reports(passed)
    check_budgets_from_runs_missing_dir_is_a_clean_zero_start(passed)
    check_budgets_to_dict_shape(passed)
    check_spent_this_run_excludes_seeded_spend_never_compounds(passed)
    check_default_budgets_match_the_prd_ceiling(passed)
    check_assert_seat_accepts_the_live_shape(passed)
    check_assert_seat_raises_on_different_identifier(passed)
    check_assert_seat_raises_on_absent_identifier(passed)
    check_assert_seat_raises_on_missing_account_id(passed)
    check_find_seat_account_scans_the_whole_page_not_just_items_0(passed)
    check_pinned_seat_constants(passed)
    check_probe_text_constants_kept_verbatim(passed)
    check_refused_4xx_write_is_refunded_but_ambiguous_write_is_not(passed)
    return passed


def check_refused_4xx_write_is_refunded_but_ambiguous_write_is_not(passed: list[str]) -> None:
    """A write row Unipile refused with a 4xx (run 30's 422 on POST /chats)
    delivered nothing, so the seed refunds it; a 5xx or an indeterminate write
    stays charged (fail closed). Reads with api_error are never refunded here."""
    import json, tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        runs = Path(d)
        (runs / "2026-09-18-wpu3b-x.json").write_text(json.dumps({"report": {
            "budgets": {"spent_this_run": {"message": 2, "invitation": 1, "profile": 1}},
            "calls": [
                {"id": "write:message:start_chat", "outcome": "probe:api_error", "detail": "HTTP 422: refused"},
                {"id": "write:message:send", "outcome": "probe:api_error", "detail": "HTTP 502: bad gateway"},
                {"id": "write:invitation:note", "outcome": "probe:indeterminate", "detail": "timeout"},
                {"id": "read:profile:1", "outcome": "probe:api_error", "detail": "HTTP 404: gone"},
            ]}}))
        b = al.Budgets.from_runs(runs)
    assert b.spent.get("message", 0) == 1, b.spent      # 2 charged, the 422 refunded, the 502 kept
    assert b.spent.get("invitation", 0) == 1, b.spent   # indeterminate stays charged
    assert b.spent.get("profile", 0) == 1, b.spent      # a read's 4xx is not a write refund
    passed.append("PASS: a 4xx-refused write is refunded by the seed; 5xx, indeterminate and read errors stay charged")


def main() -> int:
    try:
        passed = run()
    except AssertionError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for line in passed:
        print(line)
    print(f"PASS: {len(passed)} check(s) in test_allowlist.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
