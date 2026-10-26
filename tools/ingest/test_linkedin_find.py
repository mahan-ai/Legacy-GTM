"""
Tests for the LinkedIn-URL button's waterfall (linkedin_find.py, 2026-10-22).
No network: a fake treg client, scripted per preferred provider.

    python3 -m tools.ingest.test_linkedin_find
"""
from __future__ import annotations

import sys

from .linkedin_find import find_and_write

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


class _TregResp:
    def __init__(self, ok=True, body=None, cost_usd=0.0, status=200, text=""):
        self.ok, self.body, self.cost_usd, self.status, self.text = ok, body, cost_usd, status, text


class FakeTreg:
    def __init__(self, **answers: list[_TregResp]) -> None:
        self._queues = {k.replace("_", "-"): list(v) for k, v in answers.items()}
        self.calls: list[tuple[str, str, dict]] = []

    def call(self, endpoint, *, method="GET", body=None, tag="", max_cost_usd=None, headers=None):
        prefer = (headers or {}).get("X-Treg-Route-Prefer", "")
        self.calls.append((endpoint, prefer, body or {}))
        queue = self._queues.get(prefer, [])
        return queue.pop(0) if queue else _TregResp(ok=True, body={"output": {"linkedin_url": None}})


class FakeAttio:
    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.merges: list[tuple[str, str, dict]] = []

    def merge(self, obj, record_id, values):
        self.merges.append((obj, record_id, values))
        return {"ok": True}


MISS = _TregResp(ok=True, body={"output": {"linkedin_url": None}})


def test_findymail_hit_skips_fiber() -> None:
    treg = FakeTreg(findymail=[_TregResp(ok=True, body={
        "output": {"linkedin_url": "https://www.linkedin.com/in/brittany-p"},
        "_treg": {"served_by": "findymail"}}, cost_usd=0.0198)])
    attio = FakeAttio()
    result = find_and_write(record_id="r1", email="b@firm.com", attio=attio, treg=treg)
    check("found", result.found, True)
    check("url", result.linkedin_url, "https://www.linkedin.com/in/brittany-p")
    check("provider", result.provider, "findymail")
    check("only one treg call", len(treg.calls), 1)
    check("merge called once", len(attio.merges), 1)
    obj, record_id, values = attio.merges[0]
    check("merge object", obj, "people")
    check("merge writes linkedin", values["linkedin"], "https://www.linkedin.com/in/brittany-p")
    check("linkedin_source names provider", "findymail" in values["linkedin_source"], True)
    check("write applied", result.write, {"applied": True})


def test_falls_through_to_fiber_ai() -> None:
    treg = FakeTreg(
        findymail=[MISS],
        **{"fiber-ai": [_TregResp(ok=True, body={
            "output": {"linkedin_url": "https://www.linkedin.com/in/bp-2"},
            "_treg": {"served_by": "fiber-ai"}}, cost_usd=0.04)]},
    )
    attio = FakeAttio()
    result = find_and_write(record_id="r2", email="c@firm.com", attio=attio, treg=treg)
    check("found", result.found, True)
    check("provider", result.provider, "fiber-ai")
    check("steps tried", [s["step"] for s in result.steps], ["treg:findymail", "treg:fiber-ai"])


def test_full_miss_writes_nothing() -> None:
    treg = FakeTreg(findymail=[MISS], **{"fiber-ai": [MISS]})
    attio = FakeAttio()
    result = find_and_write(record_id="r3", email="d@firm.com", attio=attio, treg=treg)
    check("found", result.found, False)
    check("no write attempted", result.write, None)
    check("no merge calls", len(attio.merges), 0)
    check("both steps tried", len(result.steps), 2)


def test_no_email_refused_without_calling_anything() -> None:
    treg = FakeTreg()
    attio = FakeAttio()
    result = find_and_write(record_id="r4", email=None, attio=attio, treg=treg)
    check("found", result.found, False)
    check("error set", bool(result.error), True)
    check("nothing called", (len(treg.calls), len(attio.merges)), (0, 0))


def test_dry_run_reported_as_not_applied() -> None:
    treg = FakeTreg(findymail=[_TregResp(ok=True, body={
        "output": {"linkedin_url": "https://www.linkedin.com/in/x"},
        "_treg": {"served_by": "findymail"}})])
    attio = FakeAttio(dry_run=True)
    result = find_and_write(record_id="r5", email="e@firm.com", attio=attio, treg=treg)
    check("merge still called (attio.py owns the dry-run skip)", len(attio.merges), 1)
    check("write reports not applied", result.write, {"applied": False})


TESTS = (
    test_findymail_hit_skips_fiber,
    test_falls_through_to_fiber_ai,
    test_full_miss_writes_nothing,
    test_no_email_refused_without_calling_anything,
    test_dry_run_reported_as_not_applied,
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
    print(f"all {len(TESTS)} linkedin_find tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
