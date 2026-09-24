"""
Pure, offline transforms for the WPU13 restore rehearsal's quarantine step
(`context/process/12-linkedin-engine-prd.md` 3.7 step 3, 3.3, 10.2 WPU13;
round two F7). Python 3.14 stdlib only, no network, no wall clock read —
every "now" is `restore_at_ms`, passed in by the caller.

**U2's contract with U1 and U3** (10.2 WPU13's own unit split): U1 owns the
export/retention mechanics (`tools/linkedin/deploy/backup.py`, `backup.sh`)
and the git-worktree refusal this module calls into; U3 owns all I/O —
fetching a real Convex export, talking to the isolated deployment and to
Unipile/Attio/the run-report archive, and writing the rehearsal report.
Every decision in this file is a pure function over already-loaded dicts.

**The rule this file exists to enforce** (PRD 3.7's eight-step restore,
step 3; round two F7): a quarantine is built from the enrollment and the
calendar, NEVER from `actionEvents` or `outbox` rows, because the ordinary
reconciler starts from recorded attempts and a restore deletes exactly
those. Holding only the outbox rows that survived the restore would miss
every delivery whose row no longer exists — which is precisely the set a
restore creates. `select_quarantine` therefore reads only `enrollments`
(`state`, `nextDueAt`, `withdrawDueAt`) and the instant the restore is
being rehearsed at; `outbox` is consulted only AFTER the decision is made,
to record whether a surviving row happens to exist
(`has_surviving_outbox_row`) — evidence for U3's reconciliation pass,
never an input to the quarantine decision itself.

Not `tools/linkedin/reasons.py`, and no code here enters the engine's own
mirror test: `reasons.py` (this package) is WPU13's own closed list,
exactly like `tools/linkedin/probe/reasons.py` is WPU3b's — a different
machine, at a different time, never compared against the engine's ledger.
"""
from __future__ import annotations

import json
import os
import zipfile
from dataclasses import dataclass
from typing import Iterable

# Written by U1 (this package's sibling unit; landed alongside this unit
# in the same wave).
from tools.linkedin.deploy import backup as _backup

_inside_git_worktree = _backup.inside_git_worktree


class QuarantineError(Exception):
    """Raised when the transform is asked to do something the restore
    procedure must refuse: overwrite an existing snapshot, or write inside
    a git work tree (PRD 3.7: "no export is ever written inside the
    repo")."""


# Mirror of `convex/seats.ts`'s TERMINAL_ENROLLMENT_OUTCOMES — the states
# `control.ts`'s `abandonAttempt`/`resolveEnrollment` may terminate an
# enrollment into. A state already terminal at snapshot time has nothing
# left to quarantine. `test_quarantine.py` parses `seats.ts`'s text and
# fails, in both directions, the moment the two drift.
TERMINAL_STATES = (
    "completed_no_reply",
    "never_sent",
    "unreachable",
    "unsubscribed",
    "withdrawn",
)

# States mid-write-ahead at snapshot time (PRD 3.3, 3.4): the outbox row
# for this step may or may not have landed by the time the restore's
# export ran, so the step could have been delivered in the gap with no way
# to tell from the enrollment alone.
IN_FLIGHT_STATES = (
    "invite_sending",
    "m1_sending",
    "m2_sending",
    "m3_sending",
    "invite_indeterminate",
    "needs_human",
)

# One write-ahead step further than IN_FLIGHT_STATES: the last recorded
# step landed, but the sequence engine could have advanced and sent the
# next one before the snapshot was taken.
EVENT_DRIVEN_STATES = (
    "invite_sent",
    "connected",
    "m1_sent",
    "m2_sent",
)

QUARANTINE_BASES = (
    "in_flight_at_snapshot",
    "due_in_gap",
    "event_driven_step_possible",
    "withdraw_due_in_gap",
)


@dataclass(frozen=True)
class QuarantineRow:
    enrollment_doc_id: str
    enrollment_key: str
    seat_doc_id: str
    person_id: str
    campaign_id: str
    state: str
    next_step_id: str | None
    next_due_at: int | None
    basis: str
    has_surviving_outbox_row: bool

    @property
    def ledger_id(self) -> str:
        return self.enrollment_key


def read_snapshot_tables(zip_path: str, tables: Iterable[str]) -> dict[str, list[dict]]:
    """Reads a Convex export zip's `<table>/documents.jsonl` files for the
    named tables. A table absent from the export (e.g. an empty `slots`
    table Convex may omit entirely) reads back `[]`, never a KeyError and
    never a raised exception — an empty table is a normal snapshot state,
    not a read failure."""
    out: dict[str, list[dict]] = {t: [] for t in tables}
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        for table in tables:
            member = f"{table}/documents.jsonl"
            if member not in names:
                continue
            rows: list[dict] = []
            with zf.open(member) as fh:
                for line in fh.read().decode("utf-8").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    rows.append(json.loads(line))
            out[table] = rows
    return out


def _action_key(enrollment_key: str, step_id: str) -> str:
    return f"{enrollment_key}#{step_id}"


def select_quarantine(
    enrollments: list[dict],
    outbox: list[dict],
    *,
    restore_at_ms: int,
) -> tuple[list[QuarantineRow], list[tuple[str, str]]]:
    """THE quarantine rule (PRD 3.7 step 3, round two F7): built from the
    enrollment and the calendar alone. `outbox` is read ONLY to answer
    `has_surviving_outbox_row` for the row's own `<enrollmentId>#<nextStepId>`
    key — never to decide whether a row is quarantined. Evaluated in this
    exact order, first match wins:

    1. `state` in `TERMINAL_STATES`         -> exempt `quarantine:terminal_state`
    2. `state` in `IN_FLIGHT_STATES`        -> quarantined, `in_flight_at_snapshot`
    3. `withdrawDueAt` defined and <= now   -> quarantined, `withdraw_due_in_gap`
    4. `nextDueAt` defined and <= now       -> quarantined, `due_in_gap`
    5. `state` in `EVENT_DRIVEN_STATES`     -> quarantined, `event_driven_step_possible`
    6. `nextDueAt` defined and > now        -> exempt `quarantine:not_due_before_restore`
    7. else (e.g. `replied`, a due-less `planned`) -> exempt `quarantine:no_step_possible`

    Returns `(quarantined_rows, exempt_pairs)`; `exempt_pairs` is
    `(enrollment_key, code)` for every row this rule chose NOT to
    quarantine.
    """
    outbox_keys = {row.get("actionKey") for row in outbox}

    quarantined: list[QuarantineRow] = []
    exempt: list[tuple[str, str]] = []

    for enr in enrollments:
        enrollment_key: str = enr["enrollmentId"]
        state: str = enr["state"]
        next_step_id = enr.get("nextStepId")
        next_due_at = enr.get("nextDueAt")
        withdraw_due_at = enr.get("withdrawDueAt")

        if state in TERMINAL_STATES:
            exempt.append((enrollment_key, "quarantine:terminal_state"))
            continue

        if state in IN_FLIGHT_STATES:
            basis = "in_flight_at_snapshot"
            row_next_step_id = next_step_id
            row_next_due_at = next_due_at
        elif withdraw_due_at is not None and withdraw_due_at <= restore_at_ms:
            basis = "withdraw_due_in_gap"
            row_next_step_id = "withdraw"
            row_next_due_at = withdraw_due_at
        elif next_due_at is not None and next_due_at <= restore_at_ms:
            basis = "due_in_gap"
            row_next_step_id = next_step_id
            row_next_due_at = next_due_at
        elif state in EVENT_DRIVEN_STATES:
            basis = "event_driven_step_possible"
            row_next_step_id = next_step_id
            row_next_due_at = next_due_at
        elif next_due_at is not None and next_due_at > restore_at_ms:
            exempt.append((enrollment_key, "quarantine:not_due_before_restore"))
            continue
        else:
            exempt.append((enrollment_key, "quarantine:no_step_possible"))
            continue

        has_surviving = (
            row_next_step_id is not None
            and _action_key(enrollment_key, row_next_step_id) in outbox_keys
        )
        quarantined.append(QuarantineRow(
            enrollment_doc_id=enr.get("_id", enrollment_key),
            enrollment_key=enrollment_key,
            seat_doc_id=enr.get("seatId", ""),
            person_id=enr.get("personId", ""),
            campaign_id=enr.get("campaignId", ""),
            state=state,
            next_step_id=row_next_step_id,
            next_due_at=row_next_due_at,
            basis=basis,
            has_surviving_outbox_row=has_surviving,
        ))

    return quarantined, exempt


@dataclass(frozen=True)
class TransformResult:
    quarantined: tuple[QuarantineRow, ...]
    exempt: tuple[tuple[str, str], ...]
    outbox_quarantined: tuple[str, ...]
    control_in_snapshot: dict | None
    open_slot_ids_in_snapshot: tuple[str, ...]
    plan_ids_in_snapshot: tuple[str, ...]
    table_counts: dict


_OUTBOX_QUARANTINE_STATES = ("claimed", "sending")
_SNAPSHOT_TABLES = ("enrollments", "outbox", "control", "slots", "dayPlans")


def write_quarantined_snapshot(
    src_zip: str,
    dst_zip: str,
    *,
    restore_at_ms: int,
) -> TransformResult:
    """Copies `src_zip` to `dst_zip` member by member, byte-for-byte,
    except `enrollments/documents.jsonl` and `outbox/documents.jsonl`,
    which are rewritten line by line with the quarantine patch applied
    (PRD 3.7 step 3). Refuses (`QuarantineError`) when `dst_zip` already
    exists, or when its directory sits inside a git work tree — an export
    is never written anywhere `git add` could ever reach it.

    Enrollment patch, per quarantined row: `quarantineState:
    "quarantined"`, `quarantineReason: "sequence:restore_quarantine"`,
    `quarantinedAt: restore_at_ms`, and `quarantineClearedAt`/
    `quarantineClearedBy` removed if present. Outbox patch: a row in state
    `claimed` or `sending` becomes `state: "quarantined"`, `noRetry: True`,
    `reason: "sequence:restore_quarantine"` — every other outbox state is
    left byte-identical.

    Control patch (OI-2, decisions.md 2026-09-24 17:14: the target is BORN
    paused): the one `scope: "global"` row gets `paused: True`, `dryRun:
    True` written into the snapshot itself, before `convex import` ever
    runs — review finding: code is pushed (crons live) before import, so a
    snapshot of a running engine landing unpaused/dryRun-false would let
    `drawAllSeats`/`poll:run`/a slot job act on the restored data in the
    window between import and step 2's manual re-apply. This is belt, not
    suspenders — step 2 still re-applies both BY HAND afterwards
    (`control:pause`/`control:setDryRun`) and `proofs.control_reapplied`
    still requires `engagedAt >= import_done_ms`, so the target's control
    state always ends up hand-confirmed either way; every other field on
    that row (`engagedAt`, `engagedBy`, anything else it carries) is left
    byte-identical, and a non-global `control` row (if the schema ever
    grows one) is never touched."""
    dst_dir = os.path.dirname(os.path.abspath(dst_zip)) or "."
    if _inside_git_worktree(dst_dir):
        raise QuarantineError(
            f"refusing to write a quarantined snapshot inside a git work tree: {dst_dir}"
        )
    if os.path.exists(dst_zip):
        raise QuarantineError(f"refusing to overwrite an existing snapshot: {dst_zip}")

    tables = read_snapshot_tables(src_zip, _SNAPSHOT_TABLES)
    quarantined, exempt = select_quarantine(
        tables["enrollments"], tables["outbox"], restore_at_ms=restore_at_ms,
    )
    quarantined_by_key = {row.enrollment_key: row for row in quarantined}

    control_in_snapshot = None
    for row in tables["control"]:
        if row.get("scope") == "global":
            control_in_snapshot = {
                "paused": row.get("paused"),
                "dryRun": row.get("dryRun"),
                "engagedAt": row.get("engagedAt"),
            }
            break

    open_slot_ids = tuple(
        row["_id"] for row in tables["slots"] if row.get("state") == "open"
    )
    plan_ids = tuple(row["_id"] for row in tables["dayPlans"])

    outbox_quarantined_keys: list[str] = []

    def patch_enrollment_line(obj: dict) -> dict:
        key = obj.get("enrollmentId")
        if key not in quarantined_by_key:
            return obj
        patched = dict(obj)
        patched["quarantineState"] = "quarantined"
        patched["quarantineReason"] = "sequence:restore_quarantine"
        # A float, never a bare JSON integer: Convex's snapshot import reads
        # an integer as int64 and `quarantinedAt: v.optional(v.number())`
        # rejects it -- found by the first live rehearsal (2026-09-24),
        # where it failed the import of every quarantined row.
        patched["quarantinedAt"] = float(restore_at_ms)
        patched.pop("quarantineClearedAt", None)
        patched.pop("quarantineClearedBy", None)
        return patched

    def patch_outbox_line(obj: dict) -> dict:
        if obj.get("state") not in _OUTBOX_QUARANTINE_STATES:
            return obj
        patched = dict(obj)
        patched["state"] = "quarantined"
        patched["noRetry"] = True
        patched["reason"] = "sequence:restore_quarantine"
        outbox_quarantined_keys.append(obj.get("actionKey", ""))
        return patched

    def patch_control_line(obj: dict) -> dict:
        if obj.get("scope") != "global":
            return obj
        patched = dict(obj)
        patched["paused"] = True
        patched["dryRun"] = True
        return patched

    _copy_zip_with_patched_jsonl(src_zip, dst_zip, {
        "enrollments/documents.jsonl": patch_enrollment_line,
        "outbox/documents.jsonl": patch_outbox_line,
        "control/documents.jsonl": patch_control_line,
    })

    table_counts = {t: len(rows) for t, rows in tables.items()}

    return TransformResult(
        quarantined=tuple(quarantined),
        exempt=tuple(exempt),
        outbox_quarantined=tuple(outbox_quarantined_keys),
        control_in_snapshot=control_in_snapshot,
        open_slot_ids_in_snapshot=open_slot_ids,
        plan_ids_in_snapshot=plan_ids,
        table_counts=table_counts,
    )


def _copy_zip_with_patched_jsonl(src_zip: str, dst_zip: str, patchers: dict) -> None:
    """Copies every member of `src_zip` into `dst_zip` unchanged, except
    the members named in `patchers`, whose lines are parsed as JSON,
    passed through the matching callable, and re-serialised with
    `json.dumps(obj, separators=(",", ":"), ensure_ascii=False)` — key
    order (dicts preserve insertion order from `json.loads`), `_id` and
    `_creationTime` untouched, because every patcher above only ever adds
    or removes the specific quarantine keys named in its own docstring."""
    with zipfile.ZipFile(src_zip, "r") as src:
        with zipfile.ZipFile(dst_zip, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():
                raw = src.read(info.filename)
                patcher = patchers.get(info.filename)
                if patcher is not None:
                    out_lines = []
                    for line in raw.decode("utf-8").splitlines():
                        line = line.strip()
                        if not line:
                            continue
                        obj = json.loads(line)
                        obj = patcher(obj)
                        out_lines.append(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
                    raw = ("\n".join(out_lines) + ("\n" if out_lines else "")).encode("utf-8")
                dst.writestr(info, raw)
