"""
Pure evidence-classification rules for the WPU13 restore rehearsal's
reconciliation step (`context/process/12-linkedin-engine-prd.md` 3.7 step
4, 5.5, 6.7; round two F7). Python 3.14 stdlib only.

U3 fetches: Unipile's own read side (invitations sent, relations, chats —
PRD 5.5's existing verify-before-retry code path, run against the isolated
deployment), the Attio `linkedin_activities` rows, the committed daily
ledger files under `tools/linkedin/runs/`, and the dispatch reports under
`tools/ingest/runs/`. This file only ever DECIDES, over data it is handed:
no network, no filesystem write. `load_daily_ledgers`/
`load_dispatch_reports` are the only functions here that touch disk at
all, and only to read already-committed JSON files by a fixed naming
convention.

**Provider-read delivery (D1) is never decided here** — it is the
reconciler's live Unipile call, PRD 5.5's own code path, which U3 runs
directly. `classify_step` decides the two record-based sources this
restore rehearsal's own step 4 adds beyond that (D2: a matching Attio
activity; a stop-list match in a surviving run report) plus one calendar
fact that needs no store read at all (A1: the row's own next step is due
strictly after the pause). Everything else is `hold`, on purpose — **no
rule here may read elapsed time; a clock never clears a quarantine**
(round two F7). Only positive evidence, or a human through
`control:resolveAttempt`, ever does.
"""
from __future__ import annotations

import glob
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone

from tools.ingest.attio import Attio
from tools.linkedin.deploy.quarantine import QuarantineRow

EVIDENCE_KINDS = ("provider_read", "attio_activity", "due_after_pause", "daily_ledger_not_sent")

# The subset of PRD 5.5's disposition table marked "delivered: no" that a
# surviving run report can actually name against a quarantined row: the
# sequence-stage terminations plus the one send-stage rejection. Never a
# retriable or ambiguous code — those never authorise clearing a
# quarantine (round two F7).
DEFINITE_NOT_SENT_CODES = frozenset({
    "send:rejected",
    "sequence:unreachable",
    "sequence:already_connected",
    "sequence:invite_pending",
    "sequence:copy_invalid",
    "sequence:do_not_contact",
    "sequence:unsubscribed",
})

# Mirror of `convex/attio.ts`'s `ACTIVITY_EVENT_TYPE`, restricted to the
# four send steps this restore rehearsal ever quarantines (`withdraw` is a
# control action with no send-step Attio activity of its own).
# `test_evidence.py` parses `attio.ts`'s text and fails on drift.
ACTIVITY_EVENT_TYPE_BY_STEP: dict[str, str] = {
    "invite": "connection_request_sent",
    "m1": "message_sent",
    "m2": "message_sent",
    "m3": "message_sent",
}


@dataclass(frozen=True)
class Evidence:
    kind: str
    action_key: str
    external_id: str | None
    observed_at_ms: int | None
    source: str


@dataclass(frozen=True)
class Verdict:
    outcome: str  # "delivered" | "absent" | "hold"
    evidence: Evidence | None
    flag: str | None


def _normalize_ws(text: str) -> str:
    return " ".join(text.split())


def _ref_ids(record: dict, slug: str) -> list[str]:
    """Every `target_record_id` a reference attribute points at, read
    straight off the raw Attio record shape (`Attio.query()`'s own return
    shape, `{id, values: {slug: [{target_record_id, ...}]}}`) -- same
    approach as `tools.ingest.events._ref_ids` /
    `tools.ingest.account_state._ref_ids`, copied rather than imported
    (private to those modules)."""
    entries = (record.get("values") or {}).get(slug) or []
    return [e.get("target_record_id") for e in entries if e.get("target_record_id")]


def _iso_to_ms(value: str | None) -> int | None:
    """An Attio timestamp/date attribute's `value` is an ISO 8601 string
    (`facts.occurredAtIso` in `convex/attio.ts`), never epoch
    milliseconds."""
    if not value:
        return None
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        return int(datetime.fromisoformat(text).timestamp() * 1000)
    except ValueError:
        return None


def _ms_to_utc_date(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")


def load_daily_ledgers(runs_dir: str, since_date: str, until_date: str) -> list[dict]:
    """Reads every `<date>-daily*.json` under `runs_dir` whose date falls
    inside `[since_date, until_date]` (both inclusive, `YYYY-MM-DD`
    strings, correct to compare lexicographically)."""
    out: list[dict] = []
    for path in sorted(glob.glob(os.path.join(runs_dir, "*-daily*.json"))):
        date = os.path.basename(path)[:10]
        if since_date <= date <= until_date:
            with open(path) as fh:
                out.append(json.load(fh))
    return out


def load_dispatch_reports(runs_dir: str, since_date: str, until_date: str) -> list[dict]:
    """Reads every `<date>-dispatch*.json` and `<date>-loop-*.json` under
    `runs_dir` whose date falls inside `[since_date, until_date]`."""
    paths: set[str] = set()
    for pattern in ("*-dispatch*.json", "*-loop-*.json"):
        paths.update(glob.glob(os.path.join(runs_dir, pattern)))
    out: list[dict] = []
    for path in sorted(paths):
        date = os.path.basename(path)[:10]
        if since_date <= date <= until_date:
            with open(path) as fh:
                out.append(json.load(fh))
    return out


def _iter_ledger_stops(report: dict):
    for stage in report.get("stages", []):
        for stop in stage.get("stopped", []):
            yield stop


def classify_step(
    row: QuarantineRow,
    step_id: str,
    *,
    window_start_ms: int,
    live_paused_at_ms: int,
    daily_ledgers: list[dict],
    attio_activities: list[dict],
    step_text: str | None,
) -> Verdict:
    """Closed rules, first match wins. NO rule may read elapsed time; a
    clock never clears a quarantine (round two F7).

    (D2) an Attio `linkedin_activities` row for this person whose
    `event_type == ACTIVITY_EVENT_TYPE_BY_STEP[step_id]`, `occurred_at >=
    window_start_ms`, and (for m1/m2/m3, when both `content` and
    `step_text` exist) whitespace-normalised content equality -> delivered.

    (A1) `row.next_step_id == step_id` and `row.next_due_at is not None`
    and `row.next_due_at >= live_paused_at_ms` -> absent (the calendar
    alone proves it: the next thing this row could ever have sent was
    already scheduled for after the pause).

    (A2) a stop row in any daily ledger dated on/after the window-start
    UTC date, whose id equals `row.enrollment_doc_id` (the Convex doc id
    tick.ts's own select/govern stages stop under -- `String(enrollment.
    _id)`, never the human `<enrollment_key>` string this module's rows
    carry), and whose reason is in `DEFINITE_NOT_SENT_CODES` -> absent.
    `send.ts`'s send/record stages stop under `String(eventId)` instead (an
    actionEvents doc id), which no surviving QuarantineRow ever carries --
    the restore deletes attempts, the whole reason the quarantine is built
    from the enrollment and the calendar (PRD 3.3) -- so the one send-stage
    code in `DEFINITE_NOT_SENT_CODES` (`send:rejected`) stays in the closed
    list for a future evidence source but cannot be reconciled here today.

    Else: hold.
    """
    action_key = f"{row.enrollment_key}#{step_id}"

    expected_event_type = ACTIVITY_EVENT_TYPE_BY_STEP.get(step_id)
    if expected_event_type is not None:
        for act in attio_activities:
            # `linkedin_activities`'s real shape (01-crm-schema.md,
            # convex/attio.ts): `lead` is a reference to the person (the
            # engine's own `personId` IS the Attio person record id --
            # `attio.ts` writes `lead: [{target_object: "people",
            # target_record_id: facts.personId}]`), `event_type` a select,
            # `occurred_at` an ISO string, `content`/`provider_event_id`
            # text -- never the flat dict this used to assume.
            if row.person_id not in _ref_ids(act, "lead"):
                continue
            if Attio.value(act, "event_type") != expected_event_type:
                continue
            occurred_at = _iso_to_ms(Attio.value(act, "occurred_at"))
            if occurred_at is None or occurred_at < window_start_ms:
                continue
            content = Attio.value(act, "content")
            if step_id in ("m1", "m2", "m3") and content is not None and step_text is not None:
                if _normalize_ws(content) != _normalize_ws(step_text):
                    continue
            return Verdict(
                outcome="delivered",
                evidence=Evidence(
                    kind="attio_activity",
                    action_key=action_key,
                    external_id=Attio.value(act, "provider_event_id"),
                    observed_at_ms=occurred_at,
                    source=f"attio:linkedin_activities:{Attio.record_id(act)}",
                ),
                flag="reconcile:delivered_attio_activity",
            )

    if (row.next_step_id == step_id
            and row.next_due_at is not None
            and row.next_due_at >= live_paused_at_ms):
        return Verdict(
            outcome="absent",
            evidence=Evidence(
                kind="due_after_pause",
                action_key=action_key,
                external_id=None,
                observed_at_ms=row.next_due_at,
                source="calendar:live_paused_at",
            ),
            flag="reconcile:absent_due_after_pause",
        )

    window_start_date = _ms_to_utc_date(window_start_ms)
    for ledger in daily_ledgers:
        ledger_date = ledger.get("date") or str(ledger.get("started", ""))[:10]
        if ledger_date < window_start_date:
            continue
        run_id = ledger.get("run_id")
        for stop in _iter_ledger_stops(ledger):
            stop_id = stop.get("id")
            if stop_id != row.enrollment_doc_id:
                continue
            if stop.get("reason") in DEFINITE_NOT_SENT_CODES:
                return Verdict(
                    outcome="absent",
                    evidence=Evidence(
                        kind="daily_ledger_not_sent",
                        action_key=action_key,
                        external_id=None,
                        observed_at_ms=None,
                        source=f"ledger:{run_id}",
                    ),
                    flag="reconcile:absent_daily_ledger_not_sent",
                )

    return Verdict(outcome="hold", evidence=None, flag=None)


@dataclass(frozen=True)
class GapOrder:
    person_id: str
    campaign: str
    enrolled_date: str
    source: str


def gap_orders(
    attio_enrollments: list[dict],
    snapshot_enrollments: list[dict],
    *,
    window_start_ms: int,
) -> tuple[list[GapOrder], list[str]]:
    """Attio `campaign_enrollments` rows with `channel == "LinkedIn"` and
    `enrolled_date` on/after the window-start UTC date. Matching is by
    person id alone: `tools/linkedin/engine_client.py`'s `order_key()` and
    `tools/ingest/unipile_provider.py` key an order on
    `(campaign_id, person_id, seat_id)`, but the Attio `campaign_
    enrollments` object carries no reliable campaign-id join back onto the
    engine's own `campaignId` in the fixture data available to this unit —
    so, per this unit's own instruction, this function falls back to
    matching on person id alone and says so here rather than guessing a
    join. `GapOrder.campaign` is populated from whatever campaign
    reference the Attio row does carry (id, else name, else blank) purely
    for the human reading the rehearsal report; it plays no part in the
    match itself.

    Returns `(missing_from_snapshot, present_in_snapshot_person_ids)`.
    """
    window_start_date = _ms_to_utc_date(window_start_ms)
    snapshot_person_ids = {e.get("personId") for e in snapshot_enrollments}

    missing: list[GapOrder] = []
    present: list[str] = []

    for row in attio_enrollments:
        # `campaign_enrollments`'s real shape (01-crm-schema.md):
        # `channel` a select, `enrolled_date` a date, `person` a reference
        # (never a flat `person_id`), and no `campaign_id` attribute at all
        # -- only `campaign_name` (text) and the provider id columns.
        if Attio.value(row, "channel") != "LinkedIn":
            continue
        enrolled_date = Attio.value(row, "enrolled_date") or ""
        if enrolled_date < window_start_date:
            continue
        person_ids = _ref_ids(row, "person")
        if not person_ids:
            continue
        person_id = person_ids[0]
        if person_id in snapshot_person_ids:
            present.append(person_id)
            continue
        campaign = Attio.value(row, "campaign_name") or Attio.value(row, "instantly_campaign_id") or ""
        missing.append(GapOrder(
            person_id=person_id,
            campaign=campaign,
            enrolled_date=enrolled_date,
            source="attio:campaign_enrollments",
        ))

    return missing, present
