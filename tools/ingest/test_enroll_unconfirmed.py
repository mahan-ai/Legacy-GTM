"""Dispatch after an unconfirmed enrollment create (speed-up 2026-10-16,
integration of T3's attio.py with T4's dispatch): `Attio.create` no longer
re-sends a record create after a 5xx or no answer, it raises
`AttioCreateUnconfirmed`. Dispatch then reads the person's enrollments back
once: the row is there -> the push goes on against it (and a push failure
rolls it back as usual); not there, or the read fails -> the person stops
`push:failed` with nothing pushed, as any failed create always did.

Imports the shared fakes from test_ingest.py (safe: its tests run only
under its own `__main__` guard).

    python3 -m tools.ingest.test_enroll_unconfirmed
"""
from __future__ import annotations

import sys
from datetime import date

from .attio import AttioCreateUnconfirmed
from .dispatch import Dispatcher, segment_key
from .test_ingest import _ICP, _FakeAttio, _FakeInstantly, _campaign, _company, _person

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def _stored(values: dict, rid: str) -> dict:
    """A create's values as Attio would hand the record back on a read."""
    def one(slug, v):
        if isinstance(v, list):
            return v
        if slug in ("provider", "channel", "outcome"):
            return [{"option": {"title": v}}]
        return [{"value": v}]
    return {"id": {"record_id": rid}, "values": {k: one(k, v) for k, v in values.items()}}


class _UnconfirmedAttio(_FakeAttio):
    """The enrollment create gets no confirmed answer. `made`: Attio made
    the row anyway. `read_fails`: the read-back raises too."""

    def __init__(self, *a, made: bool, read_fails: bool = False, **kw):
        super().__init__(*a, **kw)
        self.made, self.read_fails, self.creates = made, read_fails, 0

    def create(self, obj, values):
        if self.dry_run:
            return super().create(obj, values)
        self.creates += 1
        if self.made:
            pid = values["person"][0]["target_record_id"]
            self._records[obj].append(_stored(values, f"enr-made-{pid}"))
        raise AttioCreateUnconfirmed(f"POST /objects/{obj}/records -> 502: bad gateway (create not retried)")

    def referencing(self, obj, attribute, ids, target_object="people"):
        if self.read_fails and self.creates:
            raise RuntimeError("attio read failed: simulated")
        return super().referencing(obj, attribute, ids, target_object)


def _run(*, made: bool, read_fails: bool = False, push_ok: bool = True):
    co = _company("c-un")
    person = _person("p-un", "Uma", "Nash", "uma@un.example.com", company="c-un")
    key = segment_key(person, co)[0]
    attio = _UnconfirmedAttio([person], [co], [], dry_run=False, made=made, read_fails=read_fails)
    inst = _FakeInstantly({"cid-a": _campaign(id="cid-a", name="Podcast/l4/owner/11-250/podcast-invite")},
                          membership={}, dry_run=False)
    if not push_ok:
        inst.add_lead = lambda cid, lead: False
    report = Dispatcher(attio, inst, icp=_ICP).execute({key: ["cid-a"]}, write_run_report=False)
    stops = {s["id"]: s["reason"] for st in report["ledger"] if st["name"] == "push" for s in st["stopped"]}
    return report, attio, inst, stops


def test_made_anyway_is_pushed() -> None:
    report, attio, inst, stops = _run(made=True)
    check("made anyway: one create, never re-sent", attio.creates, 1)
    check("made anyway: the lead is pushed", inst.log, [("add_lead", "uma@un.example.com")])
    check("made anyway: routed, no failure", (report["routed"], report["failures"], stops), (1, [], {}))
    check("made anyway: one enrollment row, not two", len(attio._records["campaign_enrollments"]), 1)
    check("made anyway: the queue entry is removed", ("delete", "e-p-un") in attio.log, True)


def test_made_anyway_push_failure_rolls_it_back() -> None:
    report, attio, inst, stops = _run(made=True, push_ok=False)
    check("made anyway, push refused: push:failed", stops, {"p-un": "push:failed"})
    check("made anyway, push refused: the row it found is rolled back",
          [(o, r) for o, r, _ in attio.merges if o == "campaign_enrollments"],
          [("campaign_enrollments", "enr-made-p-un")])


def test_not_made_fails_as_before() -> None:
    for read_fails in (False, True):
        report, attio, inst, stops = _run(made=False, read_fails=read_fails)
        what = "read-back failed" if read_fails else "not made"
        check(f"{what}: push:failed, nothing pushed", (stops, inst.log), ({"p-un": "push:failed"}, []))
        check(f"{what}: the create's own error is reported",
              any("create not retried" in f for f in report["failures"]), True)
        check(f"{what}: one create, never re-sent", attio.creates, 1)
        check(f"{what}: the queue entry stays", ("delete", "e-p-un") in attio.log, False)


def test_other_campaign_row_is_not_taken() -> None:
    """A row for another campaign (or another day) is not this create's."""
    co = _company("c-un")
    person = _person("p-un", "Uma", "Nash", "uma@un.example.com", company="c-un")
    old = _stored({"person": [{"target_object": "people", "target_record_id": "p-un"}],
                   "campaign_name": "Podcast/l4/owner/11-250/podcast-invite", "provider": "instantly",
                   "channel": "Email", "enrolled_date": "2026-01-02", "outcome": "Active"}, "enr-old")
    d = Dispatcher(_FakeAttio([person], [co], [old]), _FakeInstantly({}), icp=_ICP)
    values = {"campaign_name": "Podcast/l4/owner/11-250/podcast-invite", "provider": "instantly",
              "channel": "Email", "enrolled_date": date.today().isoformat(), "outcome": "Active"}
    from .dispatch import Queued
    check("an older row of the same campaign is not taken", d._enrollment_made(Queued(person, co), values), None)
    check("the same values with its date are", d._enrollment_made(
        Queued(person, co), {**values, "enrolled_date": "2026-01-02"}), {"data": old})


TESTS = (test_made_anyway_is_pushed, test_made_anyway_push_failure_rolls_it_back, test_not_made_fails_as_before,
         test_other_campaign_row_is_not_taken)


def main() -> int:
    for t in TESTS:
        n = len(FAILURES)
        try:
            t()
        except Exception as e:  # noqa: BLE001
            import traceback
            FAILURES.append(f"{t.__name__} raised {type(e).__name__}: {e}\n{traceback.format_exc()}")
        print(f"{'ok  ' if len(FAILURES) == n else 'FAIL'} {t.__name__}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILED")
        for f in FAILURES:
            print("  -", f)
        return 1
    print(f"all {len(TESTS)} unconfirmed-create dispatch tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
