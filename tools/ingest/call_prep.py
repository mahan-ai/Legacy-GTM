"""
tools/ingest/call_prep.py — the call-prep block (Luka, 2026-10-24).

When a reply's model intent (reply_agent.py's own classification, the value
written to Attio's `intent`, never Jev's cruder webhook-time signal) comes
back yes / later / question on a SALES-lane lead, `_engage` (events.py) has
already made one Attio task for this reply at webhook time, moments before
reply_agent.py's turn finishes ("{event}: {name} — review and reply"). This
module never makes a second task: it finds that one and replaces it with
the same content plus a short call-prep block, because Attio's task API has
no way to PATCH `content` (confirmed against docs.attio.com, 2026-10-24:
PATCH /v2/tasks/{id} only touches deadline_at, is_completed, linked_records,
assignees). "Append" here therefore means create-the-combined-task-first,
then delete the old one — never the other order, so a failed delete leaves
a harmless duplicate rather than a failed create leaving nothing.

No model call: the opener is one deterministic, lane-agnostic line (sales
is what gates this feature at all) written to this repo's human-copy voice
rules (no em dash, casual, no sign-off) — paying for an OpenRouter turn
whose whole output is one line of phone-call small talk is not worth it.

The phone-find kick-off (when no number is on file) is the caller's wire,
never this module's: `append_call_prep` takes an optional zero-argument
`kick_off_phone_find` callable and fires it at most once, never raising on
its own failure.
"""
from __future__ import annotations

GATE_INTENTS = ("yes", "later", "question")
BEST_WINDOWS = "10-11am or 4-5pm"
MARKER = "── Next ──"   # "── Next ──"
MAX_CONTENT_CHARS = 2000   # Attio's own task content cap

# One opener per gated intent, Luka's human-copy voice: no em dash, casual,
# no sign-off, no corporate throat-clearing. Deliberately a fixed line, not
# a model call — the whole job here is three words of phone-call small talk.
_OPENERS = {
    "yes": "Hey {first}, saw you're interested, want to jump on a quick call and sort out next steps?",
    "later": "Hey {first}, no rush at all, just wanted to say hi and see where your head's at on this.",
    "question": "Hey {first}, happy to just walk you through it on a quick call instead of typing it all out.",
}


def _first_name(name: str | None) -> str:
    name = (name or "").strip()
    return name.split()[0] if name else "there"


def opener_line(intent: str, name: str | None) -> str:
    template = _OPENERS.get(intent, _OPENERS["later"])
    return template.format(first=_first_name(name))


def _phone_from_person(person: dict | None) -> str | None:
    """Attio's phone-number attribute shape, read straight off the raw
    record (never through `Attio.value`, whose fallback chain doesn't know
    this attribute's keys)."""
    entries = ((person or {}).get("values") or {}).get("phone_numbers") or []
    if not entries:
        return None
    first = entries[0]
    return first.get("normalized_phone_number") or first.get("original_phone_number") or None


def build_block(*, intent: str, name: str | None, phone: str | None) -> str:
    phone_line = phone or "number still being found — check back shortly"
    return (
        f"\n\n{MARKER}\n"
        f"1. Reply to their email (draft waiting in Slack)\n"
        f"2. Then call: {phone_line}\n"
        f"   Best windows: {BEST_WINDOWS}\n"
        f'   Say: "{opener_line(intent, name)}"'
    )


def _task_id(row: dict) -> str | None:
    """A task's id, whichever shape it arrived in (a plain POST response
    and a GET list row have not been checked to agree)."""
    tid = (row or {}).get("id")
    if isinstance(tid, dict):
        return tid.get("task_id")
    return tid or None


def find_task(attio, person_id: str) -> dict | None:
    """The open task `_engage` made for THIS reply — the same
    `linked_object=people&linked_record_id=...` read `events.create_task`
    already uses to dedupe, filtered to an uncompleted task, newest
    `created_at` first. The newest-first sort matters the moment a person
    has replied more than once while an earlier reply's task is still open
    (confirmed live, 2026-10-24: real leads do this — a lead can answer,
    then come back days later with a follow-up question before the first
    task is ever actioned): `_engage` always creates the task for the
    CURRENT reply moments before this runs, so the newest open task is
    always the right one — an unsorted read risked finding and rewriting
    an unrelated older task while leaving the current reply's task
    untouched. Deliberately does NOT exclude a task this module already
    rewrote: a second gated reply on the same thread must find and replace
    that one again (its stale block stripped by the caller), never leave
    two live tasks for the one reply that triggered this run.
    Never raises — a read failure is a miss, not a crash."""
    try:
        rows = attio.tasks_for("people", person_id)
    except Exception:
        return None
    open_rows = sorted(
        (r for r in rows if not r.get("is_completed")),
        key=lambda r: r.get("created_at") or "", reverse=True,
    )
    if not open_rows:
        return None
    return open_rows[0]


def append_call_prep(*, attio, person_id: str, person: dict | None, intent: str, lane: str,
                      name: str | None, kick_off_phone_find=None) -> dict:
    """The feature's one entry point. Gated on `lane == "sales"` and
    `intent` in yes/later/question; a no-op dict otherwise. Never raises —
    a reply's turn must never fail over a call-prep task update.

    `kick_off_phone_find`, when given, is called with no arguments exactly
    once, only when the person has no phone on file: wiring that to the
    actual phone-find trigger (in-process or cross-Lambda) is the caller's
    job, never this module's.
    """
    result: dict = {"applied": False, "task_found": False, "phone_on_file": False}
    if lane != "sales" or intent not in GATE_INTENTS:
        result["reason"] = f"lane={lane!r} intent={intent!r} not gated"
        return result
    if not person_id:
        result["reason"] = "no person_id"
        return result

    phone = _phone_from_person(person)
    result["phone_on_file"] = bool(phone)
    block = build_block(intent=intent, name=name, phone=phone)

    task = find_task(attio, person_id)
    result["task_found"] = task is not None
    # Attio's GET /tasks names this field `content_plaintext`, not `content`
    # (confirmed live, 2026-10-24 — the write side takes `content`, the read
    # side answers `content_plaintext`; reading the wrong key silently fell
    # through to the fallback below on every real task, dropping the
    # original Jev label and reply quote `_engage` had written).
    base_content = (task or {}).get("content_plaintext") \
        or (task or {}).get("content") \
        or f"reply: {name or person_id} — review and reply"
    # Strip a block this module already appended on an earlier gated reply,
    # so a second yes/later/question never stacks "── Next ──" twice.
    base_content = base_content.split(MARKER, 1)[0].rstrip()
    new_content = (base_content + block)[:MAX_CONTENT_CHARS]

    try:
        new_id = attio.create_task(
            new_content, linked_object="people", linked_record_id=person_id,
            deadline_at=(task or {}).get("deadline_at"),
            is_completed=bool((task or {}).get("is_completed") or False),
        )
    except Exception as e:
        result["reason"] = f"create failed: {type(e).__name__}"
        return result

    applied = not getattr(attio, "dry_run", False)
    result.update(applied=applied, new_task_id=new_id)

    if task is not None and applied:
        old_id = _task_id(task)
        if old_id:
            try:
                result["deleted_old"] = attio.delete_task(old_id)
            except Exception as e:
                result["delete_error"] = f"{type(e).__name__}"

    if not phone and kick_off_phone_find is not None:
        try:
            kick_off_phone_find()
            result["phone_find_kicked_off"] = True
        except Exception as e:
            result["phone_find_kickoff_error"] = f"{type(e).__name__}"

    return result
