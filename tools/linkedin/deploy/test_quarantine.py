"""
Tests for `tools.linkedin.deploy.quarantine`. Runnable as
`python3 -m tools.linkedin.deploy.test_quarantine`, Python 3.14 standard
library only — no pytest, matching this tool's plain script-with-asserts
convention (`tools/linkedin/test_reasons.py`, `tools/finder`'s
equivalents). Builds every zip it needs in a tempfile directory at run
time; never commits a `.zip` anywhere in the repo.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from tools.linkedin.deploy import quarantine as q
from tools.linkedin.deploy.reasons import RESTORE_FLAGS, RESTORE_REASONS
from tools.ingest.ledger import Ledger

FIXTURES = Path(__file__).parent / "fixtures" / "restore"
REPO_ROOT = Path(__file__).parents[3]
SEATS_TS = REPO_ROOT / "tools" / "linkedin" / "convex" / "seats.ts"

RESTORE_AT_MS = 1700003600000
IMPORT_DONE_MS = 1700003700000


def _load_snapshot() -> dict:
    with open(FIXTURES / "snapshot_tables.json") as fh:
        data = json.load(fh)
    data.pop("_comment", None)
    return data


def _build_zip(tables: dict, path: str) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for table, rows in tables.items():
            lines = "\n".join(json.dumps(r, separators=(",", ":")) for r in rows)
            zf.writestr(f"{table}/documents.jsonl", lines + ("\n" if rows else ""))


def _fail(failures: list[str], msg: str) -> None:
    failures.append(msg)


# ---------------------------------------------------------------------------
# 1. read_snapshot_tables
# ---------------------------------------------------------------------------

def check_read_snapshot_tables(failures: list[str]) -> None:
    tables = _load_snapshot()
    with tempfile.TemporaryDirectory() as tmp:
        zpath = os.path.join(tmp, "snapshot.zip")
        _build_zip(tables, zpath)

        out = q.read_snapshot_tables(zpath, ("enrollments", "outbox", "control", "slots", "dayPlans", "seats"))
        if len(out["enrollments"]) != len(tables["enrollments"]):
            _fail(failures, f"read_snapshot_tables: enrollments count {len(out['enrollments'])} != {len(tables['enrollments'])}")
        if len(out["control"]) != 1:
            _fail(failures, f"read_snapshot_tables: control count {len(out['control'])} != 1")

        # a table absent from the export reads back [], never an exception.
        out2 = q.read_snapshot_tables(zpath, ("nonexistent_table",))
        if out2 != {"nonexistent_table": []}:
            _fail(failures, f"read_snapshot_tables: missing table did not read back [], got {out2}")


# ---------------------------------------------------------------------------
# 2. select_quarantine: every basis, every exempt code, F7
# ---------------------------------------------------------------------------

def check_select_quarantine(failures: list[str]) -> None:
    tables = _load_snapshot()
    quarantined, exempt = q.select_quarantine(tables["enrollments"], tables["outbox"], restore_at_ms=RESTORE_AT_MS)

    by_key = {row.enrollment_key: row for row in quarantined}
    exempt_by_key = dict(exempt)

    expect_quarantined = {
        "campA#p2": "in_flight_at_snapshot",
        "campA#p3": "due_in_gap",
        "campA#p4": "event_driven_step_possible",
        "campA#p5": "withdraw_due_in_gap",
        "campB#p8": "event_driven_step_possible",
    }
    for key, basis in expect_quarantined.items():
        if key not in by_key:
            _fail(failures, f"select_quarantine: expected {key} quarantined, was not")
            continue
        if by_key[key].basis != basis:
            _fail(failures, f"select_quarantine: {key}.basis = {by_key[key].basis!r}, expected {basis!r}")

    expect_exempt = {
        "campA#p1": "quarantine:terminal_state",
        "campA#p6": "quarantine:no_step_possible",
        "campA#p7": "quarantine:not_due_before_restore",
        "campB#p9": "quarantine:terminal_state",
    }
    for key, code in expect_exempt.items():
        if exempt_by_key.get(key) != code:
            _fail(failures, f"select_quarantine: exempt[{key}] = {exempt_by_key.get(key)!r}, expected {code!r}")

    # every QUARANTINE_BASES value is actually produced.
    produced_bases = {row.basis for row in quarantined}
    if produced_bases != set(q.QUARANTINE_BASES):
        _fail(failures, f"select_quarantine: produced bases {produced_bases} != QUARANTINE_BASES {set(q.QUARANTINE_BASES)}")

    # every quarantine.py exempt code constant is actually produced.
    produced_exempt_codes = {code for _, code in exempt}
    if produced_exempt_codes != set(RESTORE_REASONS["quarantine"]):
        _fail(failures, f"select_quarantine: produced exempt codes {produced_exempt_codes} != RESTORE_REASONS['quarantine'] {set(RESTORE_REASONS['quarantine'])}")

    # F7: campA#p3 is due in the gap with NO surviving outbox row.
    f7 = by_key.get("campA#p3")
    if f7 is None:
        _fail(failures, "select_quarantine: F7 row campA#p3 not quarantined")
    elif f7.has_surviving_outbox_row is not False:
        _fail(failures, f"select_quarantine: F7 row campA#p3.has_surviving_outbox_row = {f7.has_surviving_outbox_row!r}, expected False")

    # campA#p2 DOES have a surviving outbox row (obx_o1, claimed).
    p2 = by_key.get("campA#p2")
    if p2 is None or p2.has_surviving_outbox_row is not True:
        _fail(failures, f"select_quarantine: campA#p2.has_surviving_outbox_row = {getattr(p2, 'has_surviving_outbox_row', None)!r}, expected True")

    if len(quarantined) + len(exempt) != len(tables["enrollments"]):
        _fail(failures, "select_quarantine: quarantined + exempt does not account for every enrollment")


# ---------------------------------------------------------------------------
# 3. write_quarantined_snapshot: byte-identity, patch correctness, refusals
# ---------------------------------------------------------------------------

def check_write_quarantined_snapshot(failures: list[str]) -> None:
    tables = _load_snapshot()
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "src.zip")
        dst = os.path.join(tmp, "dst.zip")
        _build_zip(tables, src)

        result = q.write_quarantined_snapshot(src, dst, restore_at_ms=RESTORE_AT_MS)

        if len(result.quarantined) != 5:
            _fail(failures, f"write_quarantined_snapshot: quarantined count {len(result.quarantined)} != 5")
        if len(result.exempt) != 4:
            _fail(failures, f"write_quarantined_snapshot: exempt count {len(result.exempt)} != 4")
        if result.control_in_snapshot != {"paused": False, "dryRun": False, "engagedAt": 1700000000000}:
            _fail(failures, f"write_quarantined_snapshot: control_in_snapshot = {result.control_in_snapshot!r}")
        if set(result.open_slot_ids_in_snapshot) != {"slot_s1", "slot_s3"}:
            _fail(failures, f"write_quarantined_snapshot: open_slot_ids_in_snapshot = {result.open_slot_ids_in_snapshot!r}")
        if result.plan_ids_in_snapshot != ("plan_p1",):
            _fail(failures, f"write_quarantined_snapshot: plan_ids_in_snapshot = {result.plan_ids_in_snapshot!r}")
        if result.table_counts.get("enrollments") != len(tables["enrollments"]):
            _fail(failures, "write_quarantined_snapshot: table_counts['enrollments'] wrong")

        # byte-identity for every non-patched member. `control` is now
        # patched too (OI-2: born paused) and is checked separately below.
        with zipfile.ZipFile(src) as zsrc, zipfile.ZipFile(dst) as zdst:
            for name in ("slots/documents.jsonl",
                         "dayPlans/documents.jsonl", "seats/documents.jsonl"):
                raw_src = zsrc.read(name)
                raw_dst = zdst.read(name)
                if raw_src != raw_dst:
                    _fail(failures, f"write_quarantined_snapshot: member {name} is not byte-identical")

            # Control patch (OI-2, review finding): the global row is born
            # paused/dryRun in the snapshot itself, before `convex import`
            # ever runs, and every other field on it survives untouched.
            control_before = json.loads(zsrc.read("control/documents.jsonl").decode().splitlines()[0])
            control_after = json.loads(zdst.read("control/documents.jsonl").decode().splitlines()[0])
            if control_after.get("paused") is not True or control_after.get("dryRun") is not True:
                _fail(failures, f"write_quarantined_snapshot: control row not born paused/dryRun: {control_after}")
            if control_after.get("engagedAt") != control_before.get("engagedAt"):
                _fail(failures, "write_quarantined_snapshot: control row's engagedAt was disturbed by the pause patch")
            if control_after.get("_id") != control_before.get("_id"):
                _fail(failures, "write_quarantined_snapshot: control row's _id was disturbed by the pause patch")

            enr_after = {json.loads(l)["enrollmentId"]: json.loads(l)
                         for l in zdst.read("enrollments/documents.jsonl").decode().splitlines() if l}
            enr_before = {r["enrollmentId"]: r for r in tables["enrollments"]}

            for key, before in enr_before.items():
                after = enr_after[key]
                if key in {"campA#p2", "campA#p3", "campA#p4", "campA#p5", "campB#p8"}:
                    if after.get("quarantineState") != "quarantined":
                        _fail(failures, f"write_quarantined_snapshot: {key} quarantineState not set")
                    if after.get("quarantineReason") != "sequence:restore_quarantine":
                        _fail(failures, f"write_quarantined_snapshot: {key} quarantineReason wrong")
                    if after.get("quarantinedAt") != RESTORE_AT_MS:
                        _fail(failures, f"write_quarantined_snapshot: {key} quarantinedAt wrong")
                    if not isinstance(after.get("quarantinedAt"), float):
                        # a bare JSON integer imports as int64 and fails v.number()
                        _fail(failures, f"write_quarantined_snapshot: {key} quarantinedAt not a float")
                    if after.get("_id") != before.get("_id") or after.get("_creationTime") != before.get("_creationTime"):
                        _fail(failures, f"write_quarantined_snapshot: {key} _id/_creationTime not preserved")
                else:
                    if after != before:
                        _fail(failures, f"write_quarantined_snapshot: non-quarantined row {key} was patched: {before} -> {after}")

            obx_after = [json.loads(l) for l in zdst.read("outbox/documents.jsonl").decode().splitlines() if l]
            obx_before = {r["_id"]: r for r in tables["outbox"]}
            for row in obx_after:
                before = obx_before[row["_id"]]
                if before.get("state") in ("claimed", "sending"):
                    if row.get("state") != "quarantined" or row.get("noRetry") is not True or row.get("reason") != "sequence:restore_quarantine":
                        _fail(failures, f"write_quarantined_snapshot: outbox row {row['_id']} not patched correctly: {row}")
                else:
                    if row != before:
                        _fail(failures, f"write_quarantined_snapshot: untouched outbox row {row['_id']} changed")

            if set(result.outbox_quarantined) != {"campA#p2#invite", "campA#p5#withdraw"}:
                _fail(failures, f"write_quarantined_snapshot: outbox_quarantined = {result.outbox_quarantined!r}")


def check_refusals(failures: list[str]) -> None:
    tables = _load_snapshot()
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "src.zip")
        _build_zip(tables, src)

        # refusal: dst already exists.
        dst_exists = os.path.join(tmp, "exists.zip")
        with open(dst_exists, "w") as fh:
            fh.write("placeholder")
        try:
            q.write_quarantined_snapshot(src, dst_exists, restore_at_ms=RESTORE_AT_MS)
            _fail(failures, "write_quarantined_snapshot: did not refuse an existing dst")
        except q.QuarantineError:
            pass

        # refusal: dst is inside a git work tree (this very repo).
        dst_in_repo = str(REPO_ROOT / "tools" / "linkedin" / "runs" / "wpu13-u2-refusal-test-should-never-exist.zip")
        try:
            q.write_quarantined_snapshot(src, dst_in_repo, restore_at_ms=RESTORE_AT_MS)
            _fail(failures, "write_quarantined_snapshot: did not refuse a dst inside the git work tree")
        except q.QuarantineError:
            pass
        if os.path.exists(dst_in_repo):
            os.remove(dst_in_repo)
            _fail(failures, "write_quarantined_snapshot: wrote a file inside the repo before refusing")


# ---------------------------------------------------------------------------
# 4. Ledger balance: arrived = every snapshot enrollment
# ---------------------------------------------------------------------------

def check_ledger_balances(failures: list[str]) -> None:
    tables = _load_snapshot()
    quarantined, exempt = q.select_quarantine(tables["enrollments"], tables["outbox"], restore_at_ms=RESTORE_AT_MS)

    ledger = Ledger("linkedin", vocabulary=RESTORE_REASONS, flag_vocabulary=RESTORE_FLAGS)
    stage = ledger.stage("quarantine")
    stage.arrive([r["enrollmentId"] for r in tables["enrollments"]])

    for row in quarantined:
        stage.pass_on(row.enrollment_key)
        flag = "quarantine:outbox_row_quarantined" if row.has_surviving_outbox_row else "quarantine:no_surviving_outbox_row"
        stage.flag(row.enrollment_key, flag)
    for key, code in exempt:
        stage.stop(key, code)

    try:
        ledger.balance()
    except Exception as e:  # noqa: BLE001 - report, don't crash the suite
        _fail(failures, f"ledger did not balance: {e}")

    d = stage.to_dict()
    if d["arrived"] != len(tables["enrollments"]):
        _fail(failures, f"ledger: arrived {d['arrived']} != {len(tables['enrollments'])} snapshot enrollments")


# ---------------------------------------------------------------------------
# 4b. State/outbox variants the shared snapshot fixture doesn't happen to
# hit literally (E3's outbox row in "sending" rather than "claimed"; E4's
# invite_sent/needs_human rows with no nextDueAt/withdrawDueAt at all) --
# same code paths already proven above, pinned here so a future narrowing
# of IN_FLIGHT_STATES/_OUTBOX_QUARANTINE_STATES cannot silently drop them.
# ---------------------------------------------------------------------------

def check_state_variants(failures: list[str]) -> None:
    enrollments = [
        # needs_human: IN_FLIGHT_STATES, no due date at all.
        {"_id": "enr_x1", "enrollmentId": "campX#needs_human", "seatId": "seat1",
         "personId": "px1", "campaignId": "campX", "state": "needs_human",
         "nextStepId": "invite", "nextDueAt": None, "withdrawDueAt": None},
        # invite_sent (EVENT_DRIVEN_STATES) with nextDueAt genuinely undefined
        # and no withdrawDueAt -- must fall through to event_driven_step_possible,
        # not due_in_gap or withdraw_due_in_gap.
        {"_id": "enr_x2", "enrollmentId": "campX#invite_sent_no_due", "seatId": "seat1",
         "personId": "px2", "campaignId": "campX", "state": "invite_sent",
         "nextStepId": None, "nextDueAt": None, "withdrawDueAt": None},
    ]
    quarantined, exempt = q.select_quarantine(enrollments, [], restore_at_ms=RESTORE_AT_MS)
    by_key = {row.enrollment_key: row for row in quarantined}

    if by_key.get("campX#needs_human") is None or by_key["campX#needs_human"].basis != "in_flight_at_snapshot":
        _fail(failures, f"select_quarantine: needs_human expected in_flight_at_snapshot, got {by_key.get('campX#needs_human')}")
    if by_key.get("campX#invite_sent_no_due") is None or by_key["campX#invite_sent_no_due"].basis != "event_driven_step_possible":
        _fail(failures, f"select_quarantine: invite_sent/no-due expected event_driven_step_possible, got {by_key.get('campX#invite_sent_no_due')}")
    if exempt:
        _fail(failures, f"select_quarantine: expected no exempt rows here, got {exempt}")

    # E3 literal: an outbox row in state "sending" (not "claimed") must be
    # patched identically -- write_quarantined_snapshot's own
    # _OUTBOX_QUARANTINE_STATES covers both, this pins the second member.
    sending_enrollments = [
        {"_id": "enr_y1", "enrollmentId": "campY#p1", "seatId": "seat1",
         "personId": "py1", "campaignId": "campY", "state": "invite_sending",
         "nextStepId": "invite", "nextDueAt": None, "withdrawDueAt": None},
    ]
    sending_outbox = [
        {"_id": "obx_y1", "actionKey": "campY#p1#invite", "seatId": "seat1",
         "state": "sending", "attemptId": "att-y1-1", "claimedAt": 1700000000050},
    ]
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "src.zip")
        dst = os.path.join(tmp, "dst.zip")
        _build_zip({"enrollments": sending_enrollments, "outbox": sending_outbox,
                     "control": [], "slots": [], "dayPlans": []}, src)
        result = q.write_quarantined_snapshot(src, dst, restore_at_ms=RESTORE_AT_MS)
        if result.outbox_quarantined != ("campY#p1#invite",):
            _fail(failures, f"write_quarantined_snapshot: 'sending' outbox row not quarantined, got {result.outbox_quarantined}")
        with zipfile.ZipFile(dst) as zdst:
            rows = [json.loads(l) for l in zdst.read("outbox/documents.jsonl").decode().splitlines() if l]
        if len(rows) != 1 or rows[0].get("state") != "quarantined" or rows[0].get("noRetry") is not True:
            _fail(failures, f"write_quarantined_snapshot: 'sending' outbox row patched wrong: {rows}")


# ---------------------------------------------------------------------------
# 5. Mirror drift test against seats.ts's TERMINAL_ENROLLMENT_OUTCOMES
# ---------------------------------------------------------------------------

def check_mirror_seats_ts(failures: list[str]) -> None:
    if not SEATS_TS.exists():
        _fail(failures, f"mirror: {SEATS_TS} does not exist")
        return
    text = SEATS_TS.read_text()
    match = re.search(r"export const TERMINAL_ENROLLMENT_OUTCOMES = \[(.*?)\] as const;", text, re.DOTALL)
    if match is None:
        _fail(failures, "mirror: TERMINAL_ENROLLMENT_OUTCOMES not found in seats.ts")
        return
    ts_values = set(re.findall(r'"([^"]+)"', match.group(1)))
    if ts_values != set(q.TERMINAL_STATES):
        _fail(failures, f"mirror: TERMINAL_STATES {set(q.TERMINAL_STATES)} != seats.ts's TERMINAL_ENROLLMENT_OUTCOMES {ts_values}")


CHECKS = [
    check_read_snapshot_tables,
    check_select_quarantine,
    check_write_quarantined_snapshot,
    check_refusals,
    check_ledger_balances,
    check_state_variants,
    check_mirror_seats_ts,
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

    print(f"PASS: test_quarantine ({len(CHECKS)} check functions, 0 failures)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
