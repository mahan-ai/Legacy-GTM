"""
Tests for the call-prep block (call_prep.py, 2026-10-24) and the Attio task
primitives it needs (attio.py's `tasks_for` / `create_task` / `delete_task`).
No network: a fake Attio for call_prep.py's own gating/compose logic, and a
real `Attio` instance with `_request` stubbed for the new primitives
themselves (mirrors test_enroll_unconfirmed.py's style of subclassing the
real client rather than faking the whole HTTP layer).

    python3 -m tools.ingest.test_call_prep
"""
from __future__ import annotations

import sys

from .attio import Attio
from .call_prep import (
    GATE_INTENTS,
    MARKER,
    append_call_prep,
    build_block,
    find_task,
    opener_line,
)

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ------------------------------------------------------------------- fakes

class FakeAttio:
    """A person's tasks and record, duck-typed to the Attio interface
    `call_prep.py` actually calls: `by_ids`, `tasks_for`, `create_task`,
    `delete_task`, `.dry_run`."""

    def __init__(self, tasks: dict | None = None, people: dict | None = None,
                dry_run: bool = False) -> None:
        self.tasks = {k: list(v) for k, v in (tasks or {}).items()}
        self.people = people or {}
        self.dry_run = dry_run
        self.created: list[dict] = []
        self.deleted: list[str] = []
        self.create_fails = False
        self.delete_fails = False
        self._next = 1

    def by_ids(self, obj, ids):
        return {i: self.people[i] for i in ids if i in self.people}

    def tasks_for(self, obj, record_id):
        return list(self.tasks.get(record_id, []))

    def create_task(self, content, *, linked_object, linked_record_id,
                    deadline_at=None, is_completed=False, assignees=None):
        if self.create_fails:
            raise RuntimeError("POST /tasks -> 500")
        if self.dry_run:
            return None
        tid = f"task-{self._next}"
        self._next += 1
        self.created.append({"content": content, "linked_object": linked_object,
                             "linked_record_id": linked_record_id, "deadline_at": deadline_at,
                             "is_completed": is_completed})
        self.tasks.setdefault(linked_record_id, []).append(
            {"id": {"task_id": tid}, "content": content, "is_completed": is_completed,
             "deadline_at": deadline_at})
        return tid

    def delete_task(self, task_id):
        if self.delete_fails:
            raise RuntimeError("DELETE /tasks/{id} -> 500")
        if self.dry_run:
            return False
        self.deleted.append(task_id)
        return True


def _person(phone: str | None = None, linkedin: str | None = None) -> dict:
    values: dict = {}
    if phone:
        values["phone_numbers"] = [{"normalized_phone_number": phone}]
    if linkedin:
        values["linkedin"] = [{"value": linkedin}]
    return {"id": {"record_id": "p-1"}, "values": values}


def _engage_task(task_id: str = "task-engage-1", content: str = "reply_received: Pat Testcase — "
                 "review and reply", completed: bool = False,
                 created_at: str = "2026-10-09T00:00:00Z") -> dict:
    # `content_plaintext`, never `content` — that's the real field name
    # GET /tasks answers with (confirmed live, 2026-10-24); a fixture using
    # `content` would pass this test while hiding the exact bug that was
    # live for one real call before this field name was corrected.
    return {"id": {"task_id": task_id}, "content_plaintext": content, "is_completed": completed,
            "deadline_at": "2026-10-09T00:00:00Z", "created_at": created_at}


# ------------------------------------------------------------------ gating

def test_gate_intents_are_exactly_yes_later_question() -> None:
    check("gate intents", set(GATE_INTENTS), {"yes", "later", "question"})


def test_wrong_lane_is_a_noop() -> None:
    attio = FakeAttio(tasks={"p-1": [_engage_task()]}, people={"p-1": _person("+15551234567")})
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="yes", lane="podcast", name="Pat Testcase")
    check("not applied", result["applied"], False)
    check("no task written", attio.created, [])
    check("no task deleted", attio.deleted, [])


def test_wrong_intent_is_a_noop() -> None:
    attio = FakeAttio(tasks={"p-1": [_engage_task()]}, people={"p-1": _person("+15551234567")})
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="other", lane="sales", name="Pat Testcase")
    check("not applied", result["applied"], False)
    check("no task written", attio.created, [])


def test_no_person_id_is_a_noop() -> None:
    attio = FakeAttio()
    result = append_call_prep(attio=attio, person_id="", person=None, intent="yes",
                              lane="sales", name="Pat")
    check("not applied", result["applied"], False)
    check("no task written", attio.created, [])


# ------------------------------------------------------------- the one task

def test_existing_engage_task_is_appended_not_duplicated() -> None:
    attio = FakeAttio(tasks={"p-1": [_engage_task()]}, people={"p-1": _person("+15551234567")})
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="yes", lane="sales", name="Pat Testcase")
    check("applied", result["applied"], True)
    check("task found", result["task_found"], True)
    check("exactly one new task created", len(attio.created), 1)
    check("the old _engage task was deleted", attio.deleted, ["task-engage-1"])
    check("new content starts with the old task's content",
          attio.created[0]["content"].startswith("reply_received: Pat Testcase"), True)
    check("new content carries the call-prep marker", MARKER in attio.created[0]["content"], True)
    check("new content carries the phone on file", "+15551234567" in attio.created[0]["content"], True)
    check("the old task's deadline carried over", attio.created[0]["deadline_at"],
          "2026-10-09T00:00:00Z")


def test_two_open_tasks_updates_the_newest_not_an_arbitrary_one() -> None:
    """A lead who replies twice before the first reply's task is ever
    actioned (real, 2026-10-24 — Tyler Olivieri, Brittany Pokorzynski) ends
    up with two open tasks. `_engage` always makes the newer one for the
    reply that just arrived; this run must find and extend THAT one, never
    the older unrelated reply's task — the exact bug a plain `open_rows[0]`
    with no sort had."""
    older = _engage_task("task-older", "reply_received: Pat Testcase — review and reply\n"
                         'They wrote: "first message, weeks ago"', created_at="2026-10-01T00:00:00Z")
    newer = _engage_task("task-newer", "reply_received: Pat Testcase — review and reply\n"
                         'They wrote: "second message, just now"', created_at="2026-10-24T00:00:00Z")
    # Deliberately inserted older-first: the fix must not depend on list order.
    attio = FakeAttio(tasks={"p-1": [older, newer]}, people={"p-1": _person("+15551234567")})
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="yes", lane="sales", name="Pat Testcase")
    check("found a task", result["task_found"], True)
    check("the NEWER task was deleted, not the older one", attio.deleted, ["task-newer"])
    check("the older task is untouched and still open", attio.tasks["p-1"][0]["id"]["task_id"],
          "task-older")
    check("new content carries the newer reply's text",
          "second message, just now" in attio.created[0]["content"], True)
    check("new content does not carry the older reply's text",
          "first message, weeks ago" in attio.created[0]["content"], False)


def test_no_existing_task_creates_one_from_scratch() -> None:
    attio = FakeAttio(people={"p-1": _person("+15551234567")})
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="later", lane="sales", name="Pat Testcase")
    check("applied", result["applied"], True)
    check("task found", result["task_found"], False)
    check("one task created", len(attio.created), 1)
    check("nothing to delete", attio.deleted, [])
    check("fallback content names the person", "Pat Testcase" in attio.created[0]["content"], True)


def test_completed_task_is_never_rewritten() -> None:
    """`find_task` skips a completed task, same reasoning `events.create_task`
    uses for its own dedupe — a done task is not "the open task" any more."""
    attio = FakeAttio(tasks={"p-1": [_engage_task(completed=True)]},
                      people={"p-1": _person("+15551234567")})
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="yes", lane="sales", name="Pat Testcase")
    check("task found is False (completed is skipped)", result["task_found"], False)
    check("nothing deleted", attio.deleted, [])
    check("still writes one fresh task", len(attio.created), 1)


def test_already_rewritten_task_is_found_again_not_duplicated() -> None:
    """A second gated reply on the same thread extends the SAME call-prep
    task again, never piles up a third live task."""
    rewritten = _engage_task(task_id="task-cp-1",
                             content="reply_received: Pat Testcase — review and reply"
                                     + build_block(intent="yes", name="Pat", phone="+15551234567"))
    attio = FakeAttio(tasks={"p-1": [rewritten]}, people={"p-1": _person("+15551234567")})
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="later", lane="sales", name="Pat Testcase")
    check("found the already-rewritten task and replaced it, not a third one",
          attio.deleted, ["task-cp-1"])
    check("exactly one task after", len(attio.created), 1)


# ------------------------------------------------------------------- content

def test_content_truncated_at_attio_cap() -> None:
    attio = FakeAttio(tasks={"p-1": [_engage_task(content="x" * 1990)]},
                      people={"p-1": _person("+15551234567")})
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="yes", lane="sales", name="Pat Testcase")
    check("content never exceeds Attio's 2000-char cap", len(attio.created[0]["content"]) <= 2000, True)


def test_no_phone_says_so_and_kicks_off_the_finder() -> None:
    attio = FakeAttio(people={"p-1": _person(None)})
    kicked: list = []
    result = append_call_prep(attio=attio, person_id="p-1", person=_person(None), intent="yes",
                              lane="sales", name="Pat Testcase", kick_off_phone_find=lambda: kicked.append(1))
    check("phone_on_file is False", result["phone_on_file"], False)
    check("the block says it's being looked up",
          "check back shortly" in attio.created[0]["content"], True)
    check("the kick-off fired exactly once", kicked, [1])


def test_phone_on_file_never_kicks_off_the_finder() -> None:
    attio = FakeAttio(people={"p-1": _person("+15551234567")})
    kicked: list = []
    append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"), intent="yes",
                     lane="sales", name="Pat Testcase", kick_off_phone_find=lambda: kicked.append(1))
    check("no kick-off when a number is already on file", kicked, [])


def test_phone_find_kickoff_failure_never_raises() -> None:
    attio = FakeAttio(people={"p-1": _person(None)})

    def boom():
        raise RuntimeError("lambda invoke failed")

    result = append_call_prep(attio=attio, person_id="p-1", person=_person(None), intent="yes",
                              lane="sales", name="Pat", kick_off_phone_find=boom)
    check("the task write still applied", result["applied"], True)
    check("the kickoff failure is recorded, not raised", "phone_find_kickoff_error" in result, True)


def test_opener_line_has_no_em_dash_and_names_the_person() -> None:
    for intent in GATE_INTENTS:
        line = opener_line(intent, "Pat Testcase")
        check(f"{intent} opener names them", line.startswith("Hey Pat,"), True)
        check(f"{intent} opener has no em dash", "—" in line, False)
    check("no name falls back to 'there'", opener_line("yes", None).startswith("Hey there,"), True)


def test_create_failure_never_deletes_the_old_task() -> None:
    """Create-then-delete, never the other order: a failed create must
    leave the original task exactly as it was."""
    attio = FakeAttio(tasks={"p-1": [_engage_task()]}, people={"p-1": _person("+15551234567")})
    attio.create_fails = True
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="yes", lane="sales", name="Pat Testcase")
    check("not applied", result["applied"], False)
    check("old task never touched", attio.deleted, [])


def test_delete_failure_is_flagged_not_raised() -> None:
    """A failed delete leaves a harmless duplicate rather than failing the
    whole reply turn."""
    attio = FakeAttio(tasks={"p-1": [_engage_task()]}, people={"p-1": _person("+15551234567")})
    attio.delete_fails = True
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="yes", lane="sales", name="Pat Testcase")
    check("the new task was still created", len(attio.created), 1)
    check("the delete failure is recorded, not raised", "delete_error" in result, True)


def test_dry_run_writes_nothing() -> None:
    attio = FakeAttio(tasks={"p-1": [_engage_task()]}, people={"p-1": _person("+15551234567")},
                      dry_run=True)
    result = append_call_prep(attio=attio, person_id="p-1", person=_person("+15551234567"),
                              intent="yes", lane="sales", name="Pat Testcase")
    check("not applied in dry run", result["applied"], False)
    check("no create recorded", attio.created, [])
    check("no delete recorded", attio.deleted, [])


def test_find_task_ignores_a_completed_task_even_when_newest() -> None:
    attio = FakeAttio(tasks={"p-1": [_engage_task(task_id="done-1", completed=True),
                                     _engage_task(task_id="open-1", completed=False)]})
    found = find_task(attio, "p-1")
    check("the completed task is skipped", found["id"]["task_id"], "open-1")


# -------------------------------------------------------- the Attio methods

class _StubbedAttio(Attio):
    """The real `Attio` class with `_request` stubbed: tests the new
    primitives' own logic (dry-run guard, method/path, id extraction)
    against a fake transport, exactly as `test_enroll_unconfirmed.py`
    tests `Attio.create`'s contract."""

    def __init__(self, response=None, **kw) -> None:
        super().__init__(api_key="fake-key", **kw)
        self._response = response
        self.requests: list[tuple[str, str, object]] = []

    def _request(self, method, path, body=None, retries=None):
        self.requests.append((method, path, body))
        return self._response


def test_attio_tasks_for_reads_the_linked_object_query() -> None:
    attio = _StubbedAttio(response={"data": [{"content": "hi", "is_completed": False}]}, dry_run=True)
    rows = attio.tasks_for("people", "p-9")
    check("the GET path", attio.requests, [("GET", "/tasks?linked_object=people&linked_record_id=p-9&limit=50",
                                            None)])
    check("rows passed through", rows, [{"content": "hi", "is_completed": False}])


def test_attio_create_task_dry_run_guard() -> None:
    attio = _StubbedAttio(dry_run=True)
    tid = attio.create_task("hello", linked_object="people", linked_record_id="p-9")
    check("no request sent", attio.requests, [])
    check("writes_skipped counted", attio.writes_skipped, 1)
    check("returns None", tid, None)


def test_attio_create_task_posts_the_right_shape() -> None:
    attio = _StubbedAttio(response={"data": {"id": {"task_id": "task-99"}}}, dry_run=False)
    tid = attio.create_task("hello", linked_object="people", linked_record_id="p-9",
                            deadline_at="2026-10-30T00:00:00Z", is_completed=True)
    check("one POST /tasks", [r[:2] for r in attio.requests], [("POST", "/tasks")])
    body = attio.requests[0][2]["data"]
    check("content", body["content"], "hello")
    check("linked_records", body["linked_records"],
          [{"target_object": "people", "target_record_id": "p-9"}])
    check("deadline_at carried through", body["deadline_at"], "2026-10-30T00:00:00Z")
    check("is_completed carried through", body["is_completed"], True)
    check("task id extracted", tid, "task-99")


def test_attio_delete_task_dry_run_guard() -> None:
    attio = _StubbedAttio(dry_run=True)
    ok = attio.delete_task("task-99")
    check("no request sent", attio.requests, [])
    check("writes_skipped counted", attio.writes_skipped, 1)
    check("returns False", ok, False)


def test_attio_delete_task_sends_delete() -> None:
    attio = _StubbedAttio(response={}, dry_run=False)
    ok = attio.delete_task("task-99")
    check("one DELETE /tasks/{id}", attio.requests, [("DELETE", "/tasks/task-99", None)])
    check("returns True", ok, True)


TESTS = (
    test_gate_intents_are_exactly_yes_later_question,
    test_wrong_lane_is_a_noop,
    test_wrong_intent_is_a_noop,
    test_no_person_id_is_a_noop,
    test_existing_engage_task_is_appended_not_duplicated,
    test_two_open_tasks_updates_the_newest_not_an_arbitrary_one,
    test_no_existing_task_creates_one_from_scratch,
    test_completed_task_is_never_rewritten,
    test_already_rewritten_task_is_found_again_not_duplicated,
    test_content_truncated_at_attio_cap,
    test_no_phone_says_so_and_kicks_off_the_finder,
    test_phone_on_file_never_kicks_off_the_finder,
    test_phone_find_kickoff_failure_never_raises,
    test_opener_line_has_no_em_dash_and_names_the_person,
    test_create_failure_never_deletes_the_old_task,
    test_delete_failure_is_flagged_not_raised,
    test_dry_run_writes_nothing,
    test_find_task_ignores_a_completed_task_even_when_newest,
    test_attio_tasks_for_reads_the_linked_object_query,
    test_attio_create_task_dry_run_guard,
    test_attio_create_task_posts_the_right_shape,
    test_attio_delete_task_dry_run_guard,
    test_attio_delete_task_sends_delete,
)


def main() -> int:
    for t in TESTS:
        try:
            t()
        except Exception as e:
            FAILURES.append(f"{t.__name__} raised {e.__class__.__name__}: {e}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} call_prep tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
