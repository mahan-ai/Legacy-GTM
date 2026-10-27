"""F23.7 / F23.10 (sales hook x magnet): `report.newest` / `report.all`, the
one way to find a batch's review or dispatch report, and its CLI. Files in a
temp directory only, no network:

    python3 -m tools.ingest.test_report
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import time

from . import report

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


B = "loop-oct26-b1"


def _write(d: str, name: str, *, applied=True, started="2026-10-26T10:00:00Z", **extra) -> str:
    path = os.path.join(d, name)
    doc = {"tool": "ingest", "label": name, "started": started, "applied": applied,
           "report": extra.pop("report", {}), **extra}
    with open(path, "w") as f:
        json.dump(doc, f)
    return path


def _names(paths) -> list[str]:
    return [os.path.basename(p) for p in paths]


def _cli(argv) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = report.main(argv)
    return code, out.getvalue(), err.getvalue()


def test_order_and_suffixes() -> None:
    with tempfile.TemporaryDirectory() as d:
        _write(d, f"2026-10-26-{B}-dispatch-9.json", started="2026-10-26T10:09:00Z")
        _write(d, f"2026-10-26-{B}-dispatch-10.json", started="2026-10-26T10:10:00Z")
        check("-10 is newer than -9 (by started, never by name)",
              _names([report.newest("dispatch", B, directory=d)]), [f"2026-10-26-{B}-dispatch-10.json"])
        _write(d, f"2026-10-26-{B}-dispatch.json", started="2026-10-26T09:00:00Z")
        _write(d, f"2026-10-26-{B}-dispatch-2.json", started="2026-10-26T09:30:00Z")
        _write(d, f"2026-10-26-{B}-dispatch-retry.json", started="2026-10-26T09:45:00Z")
        check("a rerun -2 and a -retry both count; all() is in started order",
              _names(report.all("dispatch", B, directory=d)),
              [f"2026-10-26-{B}-dispatch.json", f"2026-10-26-{B}-dispatch-2.json",
               f"2026-10-26-{B}-dispatch-retry.json", f"2026-10-26-{B}-dispatch-9.json",
               f"2026-10-26-{B}-dispatch-10.json"])
        _write(d, f"2026-10-26-{B}-dispatch-dry-check.json", applied=False, started="2026-10-26T11:00:00Z")
        _write(d, f"2026-10-26-{B}-dispatch-dry.json", applied=False, started="2026-10-26T11:01:00Z")
        _write(d, f"2026-10-26-{B}-dispatch-dry-check-2.json", applied=True, started="2026-10-26T11:02:00Z")
        check("-dispatch-dry-check and -dispatch-dry never count as an apply (even marked applied)",
              _names([report.newest("dispatch", B, directory=d)]), [f"2026-10-26-{B}-dispatch-10.json"])
        check("--dry picks the dry-check reports only",
              _names(report.all("dispatch", B, dry=True, directory=d)),
              [f"2026-10-26-{B}-dispatch-dry-check.json", f"2026-10-26-{B}-dispatch-dry-check-2.json"])
        same = "2026-10-26T12:00:00Z"
        with tempfile.TemporaryDirectory() as d2:
            _write(d2, f"2026-10-26-{B}-dispatch-3.json", started=same)
            _write(d2, f"2026-10-26-{B}-dispatch-2.json", started=same)
            check("same started: then by N", _names(report.all("dispatch", B, directory=d2)),
                  [f"2026-10-26-{B}-dispatch-2.json", f"2026-10-26-{B}-dispatch-3.json"])


def test_applied_only_and_exact_stem() -> None:
    with tempfile.TemporaryDirectory() as d:
        _write(d, f"2026-10-26-{B}-review.json", started="2026-10-26T10:00:00Z",
               report={"review": {"renders": [{"record_id": "a"}]}})
        _write(d, f"2026-10-26-{B}-review-2.json", applied=False, started="2026-10-26T11:00:00Z")
        check("a dry review render (applied: false) never becomes the newest review report",
              _names([report.newest("review", B, directory=d)]), [f"2026-10-26-{B}-review.json"])
        for other in ("loop-oct26-b10", "xloop-oct26-b1", "loop-oct26"):
            _write(d, f"2026-10-26-{other}-review.json", started="2026-10-26T12:00:00Z")
            _write(d, f"2026-10-26-{other}-dispatch.json", started="2026-10-26T12:00:00Z")
        _write(d, f"2026-10-26-review-{B}.json", started="2026-10-26T12:00:00Z")
        check("b10's, another label's and the old review-<routing> label never count",
              (_names(report.all("review", B, directory=d)), report.newest("dispatch", B, directory=d)),
              ([f"2026-10-26-{B}-review.json"], None))
        _write(d, f"2026-10-27-{B}-review.json", started="2026-10-27T08:00:00Z")
        check("any date prefix", _names([report.newest("review", B, directory=d)]),
              [f"2026-10-27-{B}-review.json"])
        open(os.path.join(d, f"2026-10-28-{B}-review.json"), "w").write("{broken")
        check("an unreadable file is skipped", _names([report.newest("review", B, directory=d)]),
              [f"2026-10-27-{B}-review.json"])
        try:
            report.newest("opener", B, directory=d)
            check("an unknown kind raises", "no raise", "ValueError")
        except ValueError:
            pass
        check("a missing directory finds nothing", report.newest("review", B, directory=os.path.join(d, "no")),
              None)


def test_started_not_mtime() -> None:
    with tempfile.TemporaryDirectory() as d:
        old = _write(d, f"2026-10-26-{B}-dispatch.json", started="2026-10-26T09:00:00Z")
        new = _write(d, f"2026-10-26-{B}-dispatch-2.json", started="2026-10-26T10:00:00Z")
        now = time.time()
        os.utime(new, (now - 3600, now - 3600))      # touched in reverse order
        os.utime(old, (now, now))
        check("order follows started, not mtime", _names([report.newest("dispatch", B, directory=d)]),
              [f"2026-10-26-{B}-dispatch-2.json"])


def test_since() -> None:
    with tempfile.TemporaryDirectory() as d:
        _write(d, f"2026-10-26-{B}-dispatch.json", started="2026-10-26T09:00:00Z")
        _write(d, f"2026-10-26-{B}-dispatch-2.json", started="2026-10-26T10:00:00Z")
        _write(d, f"2026-10-26-{B}-dispatch-3.json", started=None)
        cut = report._epoch("2026-10-26T09:30:00Z")
        check("--since drops older reports (and ones with no started)",
              _names(report.all("dispatch", B, since=cut, directory=d)), [f"2026-10-26-{B}-dispatch-2.json"])
        check("--since after everything: None",
              report.newest("dispatch", B, since=cut + 7200, directory=d), None)
        check("the exact second counts", _names(report.all("dispatch", B, since=report._epoch(
            "2026-10-26T10:00:00Z"), directory=d)), [f"2026-10-26-{B}-dispatch-2.json"])


def test_canary_labels() -> None:
    with tempfile.TemporaryDirectory() as d:
        _write(d, "2026-10-27-e2e-s2-canary-review.json")
        _write(d, "2026-10-27-e2e-s2-canary-dispatch.json")
        check("e2e-s2-canary-review and -dispatch resolve for batch e2e-s2-canary",
              (_names([report.newest("review", "e2e-s2-canary", directory=d)]),
               _names([report.newest("dispatch", "e2e-s2-canary", directory=d)])),
              (["2026-10-27-e2e-s2-canary-review.json"], ["2026-10-27-e2e-s2-canary-dispatch.json"]))


def test_cli_and_print() -> None:
    with tempfile.TemporaryDirectory() as d:
        renders = [{"record_id": "a"}, {"record_id": "b"}, {"record_id": "c"}]
        p = _write(d, f"2026-10-26-{B}-review.json", report={"review": {"renders": renders, "rendered": 3}},
                   partial=False)
        code, out, _ = _cli(["newest", "--kind", "review", "--batch", B, "--dir", d])
        check("CLI newest prints the path", (code, out.strip()), (0, p))
        code, out, _ = _cli(["newest", "--kind", "review", "--batch", B, "--dir", d, "--print", "review.renders"])
        check("--print review.renders prints the count read under the nested report key, and partial",
              (code, out.strip().split("\n")), (0, [p, "review.renders: 3", "partial: false"]))
        code, out, _ = _cli(["newest", "--kind", "review", "--batch", B, "--dir", d, "--print", "review.rendered"])
        check("--print of a scalar prints its JSON", out.strip().split("\n")[1], "review.rendered: 3")
        code, out, err = _cli(["newest", "--kind", "review", "--batch", B, "--dir", d, "--print", "review.nope"])
        check("--print of a missing key exits non-zero", (code != 0, "missing key" in err), (True, True))
        code, out, err = _cli(["newest", "--kind", "dispatch", "--batch", B, "--dir", d])
        check("nothing found: exit 1, nothing on stdout", (code, out, "no dispatch report" in err), (1, "", True))
        _write(d, f"2026-10-26-{B}-review-2.json", started="2026-10-26T11:00:00Z", partial=True,
               report={"review": {"renders": renders[:2]}})
        code, out, _ = _cli(["newest", "--kind", "review", "--batch", B, "--dir", d, "--print", "review.renders"])
        check("a partial newest report prints partial: true", out.strip().split("\n")[1:],
              ["review.renders: 2", "partial: true"])
        code, out, _ = _cli(["all", "--kind", "review", "--batch", B, "--dir", d])
        check("CLI all lists every applied report", (code, len(out.strip().split("\n"))), (0, 2))
        _write(d, f"2026-10-26-{B}-dispatch-dry-check.json", applied=False, started="2026-10-26T10:30:00Z")
        code, out, _ = _cli(["newest", "--kind", "dispatch", "--batch", B, "--dir", d, "--dry",
                             "--newer-than", "review"])
        check("--newer-than review: a dry check older than the newest review report never counts",
              (code, out), (1, ""))
        _write(d, f"2026-10-26-{B}-dispatch-dry-check-2.json", applied=False, started="2026-10-26T11:00:01Z")
        code, out, _ = _cli(["newest", "--kind", "dispatch", "--batch", B, "--dir", d, "--dry",
                             "--newer-than", "review"])
        check("--newer-than review: a dry check after it does",
              (code, os.path.basename(out.strip())), (0, f"2026-10-26-{B}-dispatch-dry-check-2.json"))


def test_partial_flag_and_nested_fields() -> None:
    from .ledger import Ledger
    from .reasons import REVIEW_FLAGS, REVIEW_REASONS
    with tempfile.TemporaryDirectory() as d:
        led = Ledger("ingest", REVIEW_REASONS, REVIEW_FLAGS)
        path, built = report.write_report(tool="ingest", label=f"{B}-review", ledger=led,
                                          started="2026-10-26T10:00:00Z", ended="2026-10-26T10:00:01Z",
                                          applied=True, extra={"review": {"renders": []}}, directory=d,
                                          partial=True)
        check("write_report(partial=True) writes a top-level partial", json.load(open(path)).get("partial"), True)
        path, built = report.write_report(tool="ingest", label="x", ledger=led, started="2026-10-26T10:00:00Z",
                                          ended="2026-10-26T10:00:01Z", applied=True, directory=d)
        check("partial left out: no key at all (every other report unchanged)", "partial" in json.load(open(path)),
              False)
        top = _write(d, f"2026-10-26-{B}-dispatch.json", per_lead={"sends": [{"record_id": "a"}]},
                     pushed_by_lane={"sales": 1})
        try:
            report.dotted(json.load(open(top)), "per_lead.sends")
            check("a file with the keys at the top level only is never read as holding them", "found", "KeyError")
        except KeyError:
            pass
        nested = _write(d, f"2026-10-26-{B}-dispatch-2.json", started="2026-10-26T11:00:00Z",
                        report={"per_lead": {"sends": [{"record_id": "a"}], "held": {}, "paused": []},
                                "pushed_by_lane": {"sales": 1, "podcast": 2}})
        doc = json.load(open(nested))
        check("dotted reads under report", (len(report.dotted(doc, "per_lead.sends")),
                                            report.dotted(doc, "pushed_by_lane")), (1, {"sales": 1, "podcast": 2}))


TESTS = (test_order_and_suffixes, test_applied_only_and_exact_stem, test_started_not_mtime, test_since,
         test_canary_labels, test_cli_and_print, test_partial_flag_and_nested_fields)


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print("all report tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
