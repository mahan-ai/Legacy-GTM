"""
Tests for `tools.linkedin.deploy.evidence`. Runnable as
`python3 -m tools.linkedin.deploy.test_evidence`, Python 3.14 standard
library only.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from tools.linkedin.deploy import evidence as ev
from tools.linkedin.deploy.quarantine import QuarantineRow, TransformResult

FIXTURES = Path(__file__).parent / "fixtures" / "restore"
REPO_ROOT = Path(__file__).parents[3]
ATTIO_TS = REPO_ROOT / "tools" / "linkedin" / "convex" / "attio.ts"

WINDOW_START_MS = 1700000000000
LIVE_PAUSED_AT_MS = 1700003500000


def _fail(failures: list[str], msg: str) -> None:
    failures.append(msg)


def _load_attio_activities() -> list[dict]:
    with open(FIXTURES / "attio_activities.json") as fh:
        return json.load(fh)["activities"]


def _load_attio_enrollments() -> list[dict]:
    with open(FIXTURES / "attio_enrollments.json") as fh:
        return json.load(fh)["rows"]


def _load_daily_ledger_fixture() -> dict:
    with open(FIXTURES / "daily_ledger.json") as fh:
        return json.load(fh)


def _row(enrollment_key: str, person_id: str, *, next_step_id=None, next_due_at=None,
         state="planned", basis="due_in_gap") -> QuarantineRow:
    return QuarantineRow(
        enrollment_doc_id=f"doc-{enrollment_key}",
        enrollment_key=enrollment_key,
        seat_doc_id="seat1",
        person_id=person_id,
        campaign_id="campA",
        state=state,
        next_step_id=next_step_id,
        next_due_at=next_due_at,
        basis=basis,
        has_surviving_outbox_row=False,
    )


# ---------------------------------------------------------------------------
# 1. load_daily_ledgers / load_dispatch_reports
# ---------------------------------------------------------------------------

def check_load_functions(failures: list[str]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        files = {
            "2023-11-13-daily.json": {"date": "2023-11-13"},
            "2023-11-14-daily-a.json": {"date": "2023-11-14"},
            "2023-11-15-daily.json": {"date": "2023-11-15"},
            "2023-11-14-dispatch.json": {"date": "2023-11-14"},
            "2023-11-14-loop-podcast.json": {"date": "2023-11-14"},
            "2023-11-14-other.json": {"date": "2023-11-14"},
        }
        for name, content in files.items():
            with open(os.path.join(tmp, name), "w") as fh:
                json.dump(content, fh)

        ledgers = ev.load_daily_ledgers(tmp, "2023-11-14", "2023-11-14")
        if {l["date"] for l in ledgers} != {"2023-11-14"}:
            _fail(failures, f"load_daily_ledgers: dates {[l['date'] for l in ledgers]}, expected only 2023-11-14")
        if len(ledgers) != 1:
            _fail(failures, f"load_daily_ledgers: found {len(ledgers)}, expected 1 (2023-11-14-daily-a.json)")

        reports = ev.load_dispatch_reports(tmp, "2023-11-14", "2023-11-14")
        if len(reports) != 2:
            _fail(failures, f"load_dispatch_reports: found {len(reports)}, expected 2 (dispatch + loop-)")


# ---------------------------------------------------------------------------
# 2. classify_step: D2 (Attio activity), including whitespace normalisation
# ---------------------------------------------------------------------------

def check_classify_step_d2(failures: list[str]) -> None:
    activities = _load_attio_activities()

    # A1: campA#p2's invite step matches exactly (no content to compare).
    row_p2 = _row("campA#p2", "p2", next_step_id="invite", state="invite_sending", basis="in_flight_at_snapshot")
    v = ev.classify_step(row_p2, "invite", window_start_ms=WINDOW_START_MS, live_paused_at_ms=LIVE_PAUSED_AT_MS,
                          daily_ledgers=[], attio_activities=activities, step_text=None)
    if v.outcome != "delivered" or v.evidence is None or v.evidence.kind != "attio_activity":
        _fail(failures, f"classify_step D2 (A1): expected delivered/attio_activity, got {v}")
    elif v.evidence.external_id != "aeid-1" or v.flag != "reconcile:delivered_attio_activity":
        _fail(failures, f"classify_step D2 (A1): wrong evidence/flag: {v}")

    # A2 alone (wrong content) must NOT match campA#p4's m1 -> hold (nothing else fires).
    row_p4 = _row("campA#p4", "p4", next_step_id="m2", next_due_at=1700500000000, state="connected", basis="event_driven_step_possible")
    only_decoy = [a for a in activities if a["_fixture_id"] == "A2"]
    v2 = ev.classify_step(row_p4, "m1", window_start_ms=WINDOW_START_MS, live_paused_at_ms=LIVE_PAUSED_AT_MS,
                           daily_ledgers=[], attio_activities=only_decoy, step_text="Hi there, how are you?")
    if v2.outcome != "hold":
        _fail(failures, f"classify_step D2 (A2 decoy): expected hold, got {v2}")

    # A3: content differs only in whitespace -> must still fire D2.
    v3 = ev.classify_step(row_p4, "m1", window_start_ms=WINDOW_START_MS, live_paused_at_ms=LIVE_PAUSED_AT_MS,
                           daily_ledgers=[], attio_activities=activities, step_text="Hi there, how are you?")
    if v3.outcome != "delivered" or v3.evidence is None or v3.evidence.external_id != "aeid-3":
        _fail(failures, f"classify_step D2 (A3 whitespace-normalised): expected delivered via aeid-3, got {v3}")


# ---------------------------------------------------------------------------
# 2b. classify_step: D2 must ignore an activity dated BEFORE
# window_start_ms (exportStartedAt) even when person/event_type match --
# the activity could describe something that happened before this
# restore's own gap, never evidence for a step the gap covers.
# ---------------------------------------------------------------------------

def check_classify_step_ignores_activity_before_window(failures: list[str]) -> None:
    activities = _load_attio_activities()
    before_window = [a for a in activities if a["_fixture_id"] == "A4"]

    # next_due_at deliberately None (not the real campA#p3 due date, which
    # sits past LIVE_PAUSED_AT_MS and would fire the A1 due_after_pause rule
    # first) -- isolates the D2 before-window filter as the only rule in play.
    row_p3 = _row("campA#p3", "p3", next_step_id="invite", next_due_at=None, state="planned", basis="due_in_gap")
    v = ev.classify_step(row_p3, "invite", window_start_ms=WINDOW_START_MS, live_paused_at_ms=LIVE_PAUSED_AT_MS,
                          daily_ledgers=[], attio_activities=before_window, step_text=None)
    if v.outcome != "hold":
        _fail(failures, f"classify_step: an activity dated before window_start_ms must be ignored (expected hold), got {v}")

    # sanity: the same person/step WOULD match if the activity fixture set
    # also carried a within-window row -- proves the miss above is really
    # about the timestamp filter, not a person/event_type mismatch.
    with_a1_shape_after_window = before_window + [
        {**before_window[0], "_fixture_id": "A4-after", "values": {**before_window[0]["values"],
            "occurred_at": [{"value": "2023-11-14T22:15:00.000Z"}], "provider_event_id": [{"value": "aeid-4-after-window"}]}},
    ]
    v2 = ev.classify_step(row_p3, "invite", window_start_ms=WINDOW_START_MS, live_paused_at_ms=LIVE_PAUSED_AT_MS,
                           daily_ledgers=[], attio_activities=with_a1_shape_after_window, step_text=None)
    if v2.outcome != "delivered" or v2.evidence is None or v2.evidence.external_id != "aeid-4-after-window":
        _fail(failures, f"classify_step: same person/event_type AFTER window_start_ms must fire D2, got {v2}")


# ---------------------------------------------------------------------------
# 3. classify_step: A1 boundary (due_after_pause)
# ---------------------------------------------------------------------------

def check_classify_step_a1_boundary(failures: list[str]) -> None:
    # exactly at the boundary: next_due_at == live_paused_at_ms -> absent.
    row_at = _row("campA#pX1", "pX1", next_step_id="m2", next_due_at=LIVE_PAUSED_AT_MS, state="connected")
    v = ev.classify_step(row_at, "m2", window_start_ms=WINDOW_START_MS, live_paused_at_ms=LIVE_PAUSED_AT_MS,
                          daily_ledgers=[], attio_activities=[], step_text=None)
    if v.outcome != "absent" or v.evidence is None or v.evidence.kind != "due_after_pause":
        _fail(failures, f"classify_step A1 boundary (==): expected absent/due_after_pause, got {v}")
    elif v.flag != "reconcile:absent_due_after_pause":
        _fail(failures, f"classify_step A1 boundary (==): wrong flag: {v}")

    # one ms earlier: no rule fires -> hold.
    row_before = _row("campA#pX2", "pX2", next_step_id="m2", next_due_at=LIVE_PAUSED_AT_MS - 1, state="connected")
    v2 = ev.classify_step(row_before, "m2", window_start_ms=WINDOW_START_MS, live_paused_at_ms=LIVE_PAUSED_AT_MS,
                           daily_ledgers=[], attio_activities=[], step_text=None)
    if v2.outcome != "hold":
        _fail(failures, f"classify_step A1 boundary (-1ms): expected hold, got {v2}")


# ---------------------------------------------------------------------------
# 4. classify_step: A2 (daily ledger not-sent) and the true hold case
# ---------------------------------------------------------------------------

def check_classify_step_a2_and_hold(failures: list[str]) -> None:
    ledger = _load_daily_ledger_fixture()
    row_p6 = _row("campA#p6", "p6", next_step_id=None, next_due_at=None, state="replied", basis="due_in_gap")

    v = ev.classify_step(row_p6, "invite", window_start_ms=WINDOW_START_MS, live_paused_at_ms=LIVE_PAUSED_AT_MS,
                          daily_ledgers=[ledger], attio_activities=[], step_text=None)
    if v.outcome != "absent" or v.evidence is None or v.evidence.kind != "daily_ledger_not_sent":
        _fail(failures, f"classify_step A2: expected absent/daily_ledger_not_sent, got {v}")
    elif v.flag != "reconcile:absent_daily_ledger_not_sent" or v.evidence.source != "ledger:2023-11-14-daily":
        _fail(failures, f"classify_step A2: wrong evidence/flag: {v}")

    # Regression lock (review finding): a stop id shaped like the human
    # `<enrollment_key>` or `<enrollment_key>#<step_id>` string -- the OLD,
    # wrong match target -- must NOT fire A2. Only the real engine's own
    # `enrollment_doc_id` convention (tick.ts's `String(enrollment._id)`)
    # may match.
    human_keyed_ledger = {
        **ledger,
        "stages": [{
            "name": "select", "arrived": 1, "passed": 0,
            "stopped": [{"id": "campA#p6", "reason": "sequence:unreachable"}],
            "flags": [],
        }],
    }
    v_human = ev.classify_step(row_p6, "invite", window_start_ms=WINDOW_START_MS, live_paused_at_ms=LIVE_PAUSED_AT_MS,
                                daily_ledgers=[human_keyed_ledger], attio_activities=[], step_text=None)
    if v_human.outcome != "hold":
        _fail(failures, f"classify_step A2: a human-keyed stop id must never match, got {v_human}")

    # The true hold case: a row 'old' by any clock (far past window/pause),
    # with genuinely no evidence anywhere -- must hold, never absent, because
    # NO rule may read elapsed time (round two F7).
    row_old = _row("campA#pOld", "pOld", next_step_id="m3", next_due_at=None, state="m2_sent", basis="event_driven_step_possible")
    far_future_check_time_is_irrelevant = 9_999_999_999_999  # not a parameter classify_step even accepts
    v_old = ev.classify_step(row_old, "m3", window_start_ms=WINDOW_START_MS, live_paused_at_ms=LIVE_PAUSED_AT_MS,
                              daily_ledgers=[ledger], attio_activities=_load_attio_activities(), step_text=None)
    if v_old.outcome != "hold":
        _fail(failures, f"classify_step: a row with no matching evidence must hold regardless of age, got {v_old}")


# ---------------------------------------------------------------------------
# 5. gap_orders: finds G1 and only G1
# ---------------------------------------------------------------------------

def check_gap_orders(failures: list[str]) -> None:
    attio_enrollments = _load_attio_enrollments()
    with open(Path(__file__).parent / "fixtures" / "restore" / "snapshot_tables.json") as fh:
        snapshot = json.load(fh)
    snapshot.pop("_comment", None)

    missing, present = ev.gap_orders(attio_enrollments, snapshot["enrollments"], window_start_ms=WINDOW_START_MS)

    if [m.person_id for m in missing] != ["p_gap1"]:
        _fail(failures, f"gap_orders: missing = {[m.person_id for m in missing]}, expected only ['p_gap1']")
    if present != ["p2"]:
        _fail(failures, f"gap_orders: present = {present}, expected ['p2']")


# ---------------------------------------------------------------------------
# 6. Mirror drift test against attio.ts's ACTIVITY_EVENT_TYPE
# ---------------------------------------------------------------------------

def check_mirror_attio_ts(failures: list[str]) -> None:
    if not ATTIO_TS.exists():
        _fail(failures, f"mirror: {ATTIO_TS} does not exist")
        return
    text = ATTIO_TS.read_text()
    match = re.search(r"const ACTIVITY_EVENT_TYPE: Record<Transition, string \| null> = \{(.*?)\};", text, re.DOTALL)
    if match is None:
        _fail(failures, "mirror: ACTIVITY_EVENT_TYPE not found in attio.ts")
        return
    pairs = re.findall(r'(\w+):\s*(?:"([^"]+)"|null)', match.group(1))
    ts_map = {name: val or None for name, val in pairs}

    expected_source = {
        "invite": "invited",
        "m1": "message_sent",
        "m2": "message_sent",
        "m3": "message_sent",
    }
    for step, ts_key in expected_source.items():
        ts_value = ts_map.get(ts_key)
        py_value = ev.ACTIVITY_EVENT_TYPE_BY_STEP.get(step)
        if ts_value != py_value:
            _fail(failures, f"mirror: ACTIVITY_EVENT_TYPE_BY_STEP[{step!r}] = {py_value!r}, "
                             f"attio.ts's ACTIVITY_EVENT_TYPE[{ts_key!r}] = {ts_value!r}")


# ---------------------------------------------------------------------------
# 7. No Evidence/Verdict/report field ever named text/body/content/profileUrl
# ---------------------------------------------------------------------------

BANNED_FIELD_NAMES = {"text", "body", "content", "profileUrl"}


def check_no_banned_fields(failures: list[str]) -> None:
    for dc in (ev.Evidence, ev.Verdict, ev.GapOrder, QuarantineRow, TransformResult):
        for field in dataclasses.fields(dc):
            if field.name in BANNED_FIELD_NAMES:
                _fail(failures, f"{dc.__name__} carries a banned field name: {field.name!r}")


CHECKS = [
    check_load_functions,
    check_classify_step_d2,
    check_classify_step_ignores_activity_before_window,
    check_classify_step_a1_boundary,
    check_classify_step_a2_and_hold,
    check_gap_orders,
    check_mirror_attio_ts,
    check_no_banned_fields,
]


def main() -> int:
    failures: list[str] = []
    for check in CHECKS:
        check(failures)

    if failures:
        print(f"FAIL: {len(failures)} check(s) failed", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1

    print(f"PASS: test_evidence ({len(CHECKS)} check functions, 0 failures)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
