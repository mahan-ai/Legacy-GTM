"""
Pure post-restore proof checks for the WPU13 restore rehearsal — the five
things PRD 3.7's restore procedure and 10.2 WPU13's scope exist to prove.
Every function takes plain table dicts, of the shape `read_snapshot_tables`
(`quarantine.py`) returns, and an `import_done_ms` instant the CALLER
recorded (U3, from its own restore run) — never a clock read here. Each
function returns a list of violation strings; an empty list is a pass.

The five proofs and where each lands:
1. Zero open slot jobs AND zero seats with an `activeAttemptId` before the
   restore even starts is U3's own pre-restore read (nothing to make
   pure/offline here — it is one live query against the LIVE deployment
   before anything in this file runs).
2. `control_reapplied` — the pause and dryRun were set BY HAND after the
   restore, never trusted from the snapshot.
3. `quarantine_landed` — every row `select_quarantine` (quarantine.py)
   chose actually landed on the isolated deployment.
4/5. `no_second_send` and `no_snapshot_slot_replayed` — the two failure
   modes a restore exists to prevent.
6. `future_work_regenerated` — only FUTURE work (today's re-drawn day
   plans) exists after the restore; no snapshot plan was replayed.
"""
from __future__ import annotations

from typing import Iterable

from tools.linkedin.deploy.quarantine import QuarantineRow


def no_second_send(
    after: dict[str, list[dict]],
    delivered_keys: Iterable[str],
    *,
    import_done_ms: int,
) -> list[str]:
    """Proofs 4 and 5's "no second send" half. Three violation shapes:

    - a `delivered_keys` action key with anything other than exactly one
      `sent` outbox row;
    - any `actionEvents` row with `source == "machine"`, `actionType` in
      (`invite`, `message`, `withdraw`) and `reservedAt >= import_done_ms`
      — a machine write reserved after the restore landed, while this
      package's own rule holds all sending off until a human clears the
      review (PRD 3.7's closing rule, "until WPU13 passes a restored seat
      does not resume sending");
    - any `outbox` row with `claimedAt >= import_done_ms` whose
      `attemptId` does not start with `restore-` — a claim made after
      import that was not this rehearsal's own reconciliation writing a
      terminal state onto a retired attempt.
    """
    violations: list[str] = []

    outbox_by_key: dict[str, list[dict]] = {}
    for row in after.get("outbox", []):
        outbox_by_key.setdefault(row.get("actionKey"), []).append(row)

    for key in delivered_keys:
        rows = outbox_by_key.get(key, [])
        if len(rows) != 1 or rows[0].get("state") != "sent":
            violations.append(
                f"no_second_send: delivered key {key!r} has {len(rows)} outbox "
                f"row(s), states={[r.get('state') for r in rows]}"
            )

    for ev in after.get("actionEvents", []):
        if (ev.get("source") == "machine"
                and ev.get("actionType") in ("invite", "message", "withdraw")
                and ev.get("reservedAt", -1) >= import_done_ms):
            violations.append(
                f"no_second_send: machine actionEvent {ev.get('_id')!r} reserved at "
                f"{ev.get('reservedAt')} at or after import ({import_done_ms})"
            )

    for row in after.get("outbox", []):
        claimed_at = row.get("claimedAt")
        if claimed_at is not None and claimed_at >= import_done_ms:
            attempt_id = row.get("attemptId", "")
            if not attempt_id.startswith("restore-"):
                violations.append(
                    f"no_second_send: outbox row {row.get('actionKey')!r} claimed at "
                    f"{claimed_at} at or after import under non-restore attemptId {attempt_id!r}"
                )

    return violations


def no_snapshot_slot_replayed(
    after: dict[str, list[dict]],
    *,
    open_slot_ids: Iterable[str],
    import_done_ms: int,
    must_expire_slot_ids: Iterable[str] | None = None,
) -> list[str]:
    """Proof 5: zero slots anywhere carry `consumedAt >= import_done_ms` —
    a slot consumed at or after the restore's own import instant would be
    a replayed snapshot slot, since only future work is ever meant to be
    drawn after a restore. This alone covers every snapshot-open slot,
    regardless of which day it belongs to.

    A snapshot-open slot is additionally required to read `expired` with
    no `consumedAt`, but ONLY when its id is in `must_expire_slot_ids` --
    the slots belonging to the exact `(seat, localDate)` plan `plan:
    redrawDay` was actually asked to redraw for that seat (the caller
    resolves this from the SNAPSHOT's own `slots`/`dayPlans`, matched
    against each seat's CURRENT `localDate`). `plan:redrawDay` (via
    `drawDayForSeat`) only ever expires open slots belonging to the
    revision it supersedes for that one plan; an open slot from an
    EARLIER local date on the same seat is simply untouched by a redraw of
    today's plan -- it stays `open` unless `drawAllSeats`'s own stale-slot
    sweep happens to run first -- and requiring it to read `expired` here
    used to fail a restore that replayed nothing at all (review finding).
    `must_expire_slot_ids=None` (the default) falls back to
    `open_slot_ids` -- every snapshot-open slot is in scope -- so an
    existing caller that has not been taught the distinction keeps its
    old, stricter behaviour rather than silently loosening."""
    violations: list[str] = []
    open_slot_ids = set(open_slot_ids)
    must_expire = open_slot_ids if must_expire_slot_ids is None else set(must_expire_slot_ids)
    slots_by_id = {row["_id"]: row for row in after.get("slots", [])}

    for slot_id in must_expire:
        row = slots_by_id.get(slot_id)
        if row is None:
            violations.append(
                f"no_snapshot_slot_replayed: snapshot-open slot {slot_id!r} missing after restore"
            )
            continue
        if row.get("state") != "expired" or row.get("consumedAt") is not None:
            violations.append(
                f"no_snapshot_slot_replayed: snapshot-open slot {slot_id!r} is "
                f"state={row.get('state')!r} consumedAt={row.get('consumedAt')!r}, "
                f"expected state='expired' consumedAt=None"
            )

    for row in after.get("slots", []):
        consumed_at = row.get("consumedAt")
        if consumed_at is not None and consumed_at >= import_done_ms:
            violations.append(
                f"no_snapshot_slot_replayed: slot {row.get('_id')!r} consumed at "
                f"{consumed_at}, at or after import ({import_done_ms})"
            )

    return violations


def future_work_regenerated(
    after: dict[str, list[dict]],
    *,
    snapshot_plan_ids: Iterable[str],
    seat_ids: Iterable[str],
    local_dates: dict[str, str],
    import_done_ms: int,
    ineligible_seat_ids: Iterable[str] = (),
) -> dict[str, str]:
    """Proof 6: for each seat, was a FRESH day plan drawn (never a replay
    of a snapshot plan) for its own local date. Returns `seat_id ->
    'drawn' | 'ineligible' | 'missing'`.

    `'drawn'` means a `dayPlans` row exists for that seat, whose
    `localDate == local_dates[seat_id]`, whose `_id` is NOT one of
    `snapshot_plan_ids`, whose `superseded` is false, and whose `drawnAt
    >= import_done_ms`. `'ineligible'` is this function's own answer for a
    seat in `ineligible_seat_ids` (a halted, retired, provisioning,
    seat-paused or Unipile-locked seat — `plan:redrawDay`/`drawDayForSeat`
    draw no plan for one at all, by design) OR a seat with no entry in
    `local_dates` at all — nothing to check, never judged either way.
    `control:status`'s `localDate` is a required field (`v.string()`), so
    every seat carries one regardless of eligibility; reading eligibility
    off `local_dates` alone therefore never fires and every ineligible seat
    used to read `missing` instead (review finding) — the caller passes
    `ineligible_seat_ids`, read from the seat's own `governState`/`paused`/
    `isLocked`, so this function never has to guess eligibility from a
    field that cannot express it. `'missing'` is every other case: no plan
    at all, or every candidate plan is either a snapshot replay,
    superseded, or drawn before the import instant."""
    snapshot_plan_ids = set(snapshot_plan_ids)
    ineligible_seat_ids = set(ineligible_seat_ids)
    plans_by_seat: dict[str, list[dict]] = {}
    for row in after.get("dayPlans", []):
        plans_by_seat.setdefault(row.get("seatId"), []).append(row)

    result: dict[str, str] = {}
    for seat_id in seat_ids:
        if seat_id in ineligible_seat_ids:
            result[seat_id] = "ineligible"
            continue
        local_date = local_dates.get(seat_id)
        if local_date is None:
            result[seat_id] = "ineligible"
            continue
        outcome = "missing"
        for row in plans_by_seat.get(seat_id, []):
            if row.get("localDate") != local_date:
                continue
            if row.get("_id") in snapshot_plan_ids:
                continue
            if row.get("superseded"):
                continue
            drawn_at = row.get("drawnAt")
            if drawn_at is not None and drawn_at >= import_done_ms:
                outcome = "drawn"
                break
        result[seat_id] = outcome
    return result


def quarantine_landed(after: dict[str, list[dict]], expected: Iterable[QuarantineRow]) -> list[str]:
    """Proof 3: every row `select_quarantine` chose actually landed on the
    isolated deployment's `enrollments` table with the expected state and
    reason."""
    violations: list[str] = []
    by_key = {row.get("enrollmentId"): row for row in after.get("enrollments", [])}
    for exp in expected:
        row = by_key.get(exp.enrollment_key)
        if row is None:
            violations.append(f"quarantine_landed: enrollment {exp.enrollment_key!r} missing after restore")
            continue
        if row.get("quarantineState") != "quarantined":
            violations.append(
                f"quarantine_landed: enrollment {exp.enrollment_key!r} quarantineState="
                f"{row.get('quarantineState')!r}, expected 'quarantined'"
            )
        if row.get("quarantineReason") != "sequence:restore_quarantine":
            violations.append(
                f"quarantine_landed: enrollment {exp.enrollment_key!r} quarantineReason="
                f"{row.get('quarantineReason')!r}, expected 'sequence:restore_quarantine'"
            )
    return violations


def control_reapplied(status_global: dict, *, by: str, import_done_ms: int) -> list[str]:
    """Proof 2: `control:pause` and `dryRun` were RE-APPLIED BY HAND after
    the restore (PRD 3.7 step 2), never trusted from the snapshot."""
    violations: list[str] = []
    if status_global.get("paused") is not True:
        violations.append(f"control_reapplied: paused={status_global.get('paused')!r}, expected True")
    if status_global.get("dryRun") is not True:
        violations.append(f"control_reapplied: dryRun={status_global.get('dryRun')!r}, expected True")
    if status_global.get("engagedBy") != by:
        violations.append(f"control_reapplied: engagedBy={status_global.get('engagedBy')!r}, expected {by!r}")
    engaged_at = status_global.get("engagedAt")
    if engaged_at is None or engaged_at < import_done_ms:
        violations.append(
            f"control_reapplied: engagedAt={engaged_at!r}, expected >= import_done_ms ({import_done_ms})"
        )
    return violations
