"""
Tests for `tools.linkedin.deploy.proofs`. Runnable as
`python3 -m tools.linkedin.deploy.test_proofs`, Python 3.14 standard
library only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from tools.linkedin.deploy import proofs as pr
from tools.linkedin.deploy import quarantine as q

FIXTURES = Path(__file__).parent / "fixtures" / "restore"

RESTORE_AT_MS = 1700003600000
IMPORT_DONE_MS = 1700003700000


def _fail(failures: list[str], msg: str) -> None:
    failures.append(msg)


def _load(name: str) -> dict:
    with open(FIXTURES / name) as fh:
        data = json.load(fh)
    data.pop("_comment", None)
    return data


def _expected_quarantine_rows() -> list[q.QuarantineRow]:
    snapshot = _load("snapshot_tables.json")
    quarantined, _ = q.select_quarantine(snapshot["enrollments"], snapshot["outbox"], restore_at_ms=RESTORE_AT_MS)
    return quarantined


DELIVERED_KEYS = ["campA#p2#invite"]
OPEN_SLOT_IDS = ["slot_s1", "slot_s3"]
SNAPSHOT_PLAN_IDS = ["plan_p1"]
SEAT_IDS = ["seat1"]
LOCAL_DATES = {"seat1": "2023-11-15"}


def check_ok_file_all_proofs_pass(failures: list[str]) -> None:
    after = _load("after_tables_ok.json")
    expected = _expected_quarantine_rows()

    v1 = pr.no_second_send(after, DELIVERED_KEYS, import_done_ms=IMPORT_DONE_MS)
    if v1:
        _fail(failures, f"no_second_send on after_tables_ok.json: expected [], got {v1}")

    v2 = pr.no_snapshot_slot_replayed(after, open_slot_ids=OPEN_SLOT_IDS, import_done_ms=IMPORT_DONE_MS)
    if v2:
        _fail(failures, f"no_snapshot_slot_replayed on after_tables_ok.json: expected [], got {v2}")

    v3 = pr.quarantine_landed(after, expected)
    if v3:
        _fail(failures, f"quarantine_landed on after_tables_ok.json: expected [], got {v3}")

    result = pr.future_work_regenerated(after, snapshot_plan_ids=SNAPSHOT_PLAN_IDS, seat_ids=SEAT_IDS,
                                         local_dates=LOCAL_DATES, import_done_ms=IMPORT_DONE_MS)
    if result != {"seat1": "drawn"}:
        _fail(failures, f"future_work_regenerated on after_tables_ok.json: expected drawn, got {result}")

    v5 = pr.control_reapplied({"paused": True, "dryRun": True, "engagedBy": "mahan", "engagedAt": IMPORT_DONE_MS + 10},
                               by="mahan", import_done_ms=IMPORT_DONE_MS)
    if v5:
        _fail(failures, f"control_reapplied on the ok status: expected [], got {v5}")


def check_violations_file_names_each_planted_violation(failures: list[str]) -> None:
    after = _load("after_tables_violations.json")
    expected = _expected_quarantine_rows()

    v1 = pr.no_second_send(after, DELIVERED_KEYS, import_done_ms=IMPORT_DONE_MS)
    if not any("campA#p2#invite" in v and "2 outbox" in v for v in v1):
        _fail(failures, f"no_second_send: expected a violation naming campA#p2#invite's 2 outbox rows, got {v1}")
    if not any("ae_bad1" in v for v in v1):
        _fail(failures, f"no_second_send: expected a violation naming the machine actionEvent ae_bad1, got {v1}")
    if not any("campA#p4#m1" in v for v in v1):
        _fail(failures, f"no_second_send: expected a violation naming the non-restore-attemptId outbox row, got {v1}")

    v2 = pr.no_snapshot_slot_replayed(after, open_slot_ids=OPEN_SLOT_IDS, import_done_ms=IMPORT_DONE_MS)
    if not any("slot_s1" in v for v in v2):
        _fail(failures, f"no_snapshot_slot_replayed: expected a violation naming slot_s1 (still open), got {v2}")
    if not any("slot_s3" in v for v in v2):
        _fail(failures, f"no_snapshot_slot_replayed: expected a violation naming slot_s3 (consumed after import), got {v2}")

    v3 = pr.quarantine_landed(after, expected)
    if not any("campA#p3" in v for v in v3):
        _fail(failures, f"quarantine_landed: expected a violation naming campA#p3 (cleared, not quarantined), got {v3}")

    result = pr.future_work_regenerated(after, snapshot_plan_ids=SNAPSHOT_PLAN_IDS, seat_ids=SEAT_IDS,
                                         local_dates=LOCAL_DATES, import_done_ms=IMPORT_DONE_MS)
    if result != {"seat1": "missing"}:
        _fail(failures, f"future_work_regenerated: expected missing (no fresh plan drawn), got {result}")

    v5 = pr.control_reapplied({"paused": False, "dryRun": True, "engagedBy": "mahan", "engagedAt": IMPORT_DONE_MS + 50},
                               by="mahan", import_done_ms=IMPORT_DONE_MS)
    if not any("paused" in v for v in v5):
        _fail(failures, f"control_reapplied: expected a violation naming paused=False, got {v5}")


def check_control_reapplied_other_fields(failures: list[str]) -> None:
    # engagedBy wrong.
    v = pr.control_reapplied({"paused": True, "dryRun": True, "engagedBy": "someone_else", "engagedAt": IMPORT_DONE_MS + 1},
                              by="mahan", import_done_ms=IMPORT_DONE_MS)
    if not any("engagedBy" in x for x in v):
        _fail(failures, f"control_reapplied: expected an engagedBy violation, got {v}")

    # engagedAt before import.
    v2 = pr.control_reapplied({"paused": True, "dryRun": True, "engagedBy": "mahan", "engagedAt": IMPORT_DONE_MS - 1},
                               by="mahan", import_done_ms=IMPORT_DONE_MS)
    if not any("engagedAt" in x for x in v2):
        _fail(failures, f"control_reapplied: expected an engagedAt violation, got {v2}")


def check_future_work_regenerated_ineligible_seat(failures: list[str]) -> None:
    after = _load("after_tables_ok.json")
    result = pr.future_work_regenerated(after, snapshot_plan_ids=SNAPSHOT_PLAN_IDS, seat_ids=["seat1", "seat_unplanned"],
                                         local_dates={"seat1": "2023-11-15"}, import_done_ms=IMPORT_DONE_MS)
    if result.get("seat_unplanned") != "ineligible":
        _fail(failures, f"future_work_regenerated: a seat with no local_dates entry must read 'ineligible', got {result}")


def check_must_expire_slot_ids_scopes_the_open_requirement(failures: list[str]) -> None:
    # Regression lock (review finding): an open snapshot slot outside
    # `must_expire_slot_ids` (an earlier local date's leftover, never
    # touched by `plan:redrawDay`'s redraw of TODAY's plan) must not be
    # flagged just for staying `open`. `slot_s3` stays flagged regardless
    # of scoping -- it was actually CONSUMED after import, which the
    # second, unconditional half of the proof always checks.
    after = _load("after_tables_violations.json")

    v = pr.no_snapshot_slot_replayed(
        after, open_slot_ids=OPEN_SLOT_IDS, import_done_ms=IMPORT_DONE_MS,
        must_expire_slot_ids=["slot_s3"],
    )
    if any("slot_s1" in x for x in v):
        _fail(failures, f"no_snapshot_slot_replayed: slot_s1 is out of scope and must not be "
                         f"flagged for staying open, got {v}")
    if not any("slot_s3" in x for x in v):
        _fail(failures, f"no_snapshot_slot_replayed: slot_s3 (consumed after import) must still "
                         f"be flagged regardless of scoping, got {v}")

    # The default (must_expire_slot_ids=None) keeps the old, stricter
    # behaviour: every snapshot-open slot is in scope, slot_s1 included.
    v_default = pr.no_snapshot_slot_replayed(after, open_slot_ids=OPEN_SLOT_IDS, import_done_ms=IMPORT_DONE_MS)
    if not any("slot_s1" in x for x in v_default):
        _fail(failures, f"no_snapshot_slot_replayed: default scope (None) must still flag slot_s1, got {v_default}")


CHECKS = [
    check_ok_file_all_proofs_pass,
    check_violations_file_names_each_planted_violation,
    check_control_reapplied_other_fields,
    check_future_work_regenerated_ineligible_seat,
    check_must_expire_slot_ids_scopes_the_open_requirement,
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

    print(f"PASS: test_proofs ({len(CHECKS)} check functions, 0 failures)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
