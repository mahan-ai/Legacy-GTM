"""
Tests for the bank speed-up (2026-10-16, track T3): each company saved once
per run with its rows' values merged, people writes unchanged, and the Attio
client's Retry-After (seconds or HTTP-date, plus jitter) and its rule that a
record create is never sent twice after a 5xx or a timeout. No network: the
bank fixtures run through test_bank's FakeAttio, and the transport tests swap
`urllib.request.urlopen` and `time.sleep`.

    python3 -m tools.ingest.test_bank_attio
"""
from __future__ import annotations

import contextlib
import email.utils
import io
import json
import os
import random
import socket
import sys
import tempfile
import time
import urllib.error
import urllib.request

from . import attio as attio_mod
from . import report, run
from .attio import Attio, AttioCreateUnconfirmed, AttioError, _retry_after_seconds
from .normalize import Row
from .test_bank import (ACCOUNTS_CSV, CO_ALPHA, CO_BRAVO, CO_CHARLIE, PEOPLE_CSV, FakeAttio,
                        _attio_class, _crm, _run, _swap)
from .write import Writer

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


@contextlib.contextmanager
def _env(**kv):
    old = {k: os.environ.get(k) for k in kv}
    for k, v in kv.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _company_writes(fake) -> list[tuple[str, dict]]:
    """The write station's company PUTs: the stamp's own PUT (people_found_at)
    is a separate station and left out."""
    return [(rid, v) for obj, rid, v in fake.merges
            if obj == "companies" and "people_found_at" not in v]


def _people_writes(fake):
    return ([(rid, v) for obj, rid, v in fake.merges if obj == "people"],
            [v for obj, v in fake.creates if obj == "people"],
            [(rid, v) for obj, rid, v in fake.patches if obj == "people"])


def _cli(fake, *extra, env=None):
    """run.py's `run` over the bank fixture, on a fake, report into a tempdir."""
    with tempfile.TemporaryDirectory() as tmp, _swap(report, RUNS_DIR=tmp), \
            _swap(run, Attio=_attio_class(fake)), _env(**(env or {})), \
            contextlib.redirect_stdout(io.StringIO()) as out:
        code = run.main(["run", PEOPLE_CSV, "--source", "finder", "--accounts-file",
                         ACCOUNTS_CSV, "--no-llm", "--label", "t3", *extra])
        folder = os.path.join(tmp, "ingest")
        with open(os.path.join(folder, os.listdir(folder)[0])) as f:
            on_disk = json.load(f)
    return code, out.getvalue(), on_disk


# ------------------------------------------------------------ bank: the CLI

def test_cli_one_company_write_each() -> None:
    """The batch path (run.py): every company written once, with the switch
    off it is today's one write per row, and the people writes are the same
    either way."""
    people, companies = _crm()
    on = FakeAttio(people, companies, dry_run=False)
    code, out, on_disk = _cli(on, "--apply", env={"DEDUPE_COMPANY_WRITES": None})
    check("cli on: exit 0", code, 0)
    writes = _company_writes(on)
    ids = [rid for rid, _ in writes]
    check("cli on: one company write per company", sorted(ids), sorted(set(ids)))
    check("cli on: alpha, bravo and charlie each written", sorted(ids),
          sorted([CO_ALPHA, CO_BRAVO, CO_CHARLIE]))
    check("cli on: every write carries the run's source_list",
          {v.get("source_list") for _, v in writes}, {"finder_persona.csv"})
    cw = on_disk["report"]["company_writes"]
    check("cli on: report counts each company once",
          (cw["created"] + cw["updated"] + cw["unchanged"], cw["once_per_run"]), (3, True))
    check("cli on: the repeat rows are counted", cw["repeated"] > 0, True)
    check("cli on: printed", "rows at a company already saved this run" in out, True)
    check("cli on: report carries throttled for Attio", on_disk["report"]["throttled"],
          {"attio": 0})

    people, companies = _crm()
    off = FakeAttio(people, companies, dry_run=False)
    code, out, on_disk = _cli(off, "--apply", env={"DEDUPE_COMPANY_WRITES": "0"})
    check("cli off: exit 0", code, 0)
    off_ids = [rid for rid, _ in _company_writes(off)]
    check("cli off: one write per row again (today's behaviour)",
          len(off_ids) > len(set(off_ids)), True)
    check("cli off: report says so", on_disk["report"]["company_writes"]["once_per_run"], False)
    check("people writes are the same with the switch on and off",
          _people_writes(on), _people_writes(off))
    check("queue posts are the same with the switch on and off", on.entry_posts, off.entry_posts)
    check("stamps are the same with the switch on and off",
          [m for m in on.merges if "people_found_at" in m[2]],
          [m for m in off.merges if "people_found_at" in m[2]])


def test_cli_dry_run_counts_like_apply() -> None:
    people, companies = _crm()
    fake = FakeAttio(people, companies, dry_run=True)
    code, out, on_disk = _cli(fake)
    cw = on_disk["report"]["company_writes"]
    check("dry: exit 0", code, 0)
    check("dry: three companies would be written once each", cw["updated"], 3)
    check("dry: nothing written", fake.merges, [])


def test_pipeline_one_company_write_each() -> None:
    """The Lambda path (pipeline.run_pipeline) never plans: the lazy dedupe
    alone still writes each fixture company once."""
    people, companies = _crm()
    fake = FakeAttio(people, companies, dry_run=False)
    with tempfile.TemporaryDirectory() as tmp, _env(DEDUPE_COMPANY_WRITES=None):
        result = _run(fake, tmp, apply=True)
    check("pipeline: balanced", result.get("balanced"), True)
    ids = [rid for rid, _ in _company_writes(fake)]
    check("pipeline: one company write per company", sorted(ids), sorted(set(ids)))


# ---------------------------------------------------------- bank: the Writer

class _Resolver:
    def __init__(self):
        self.remembered = []

    def remember_company(self, domain, record):
        self.remembered.append((domain, record))

    def remember_person(self, linkedin, email, record):
        pass


def _co(rid: str, domain: str, **values) -> dict:
    vals = {"domains": [{"domain": domain}], "name": [{"value": rid.upper()}]}
    for k, v in values.items():
        vals[k] = [{"value": v}]
    return {"id": {"record_id": rid}, "values": vals}


def _row(i: int, record: dict | None, domain: str, **kw) -> Row:
    return Row(source_index=i, raw={}, name=f"P{i} Q", first_name=f"P{i}", last_name="Q",
               linkedin=f"https://www.linkedin.com/in/p{i}-q", company_domain=domain,
               company_record=record, **kw)


def test_writer_merged_values_once() -> None:
    """Three rows at one company: the first row writes the merged values
    (the first row's convention, the second row's catch_all), the others
    write nothing. Off, each row writes its own."""
    x = _co("co-x", "x-pm.example.com")
    rows = [_row(1, x, "x-pm.example.com"),
            _row(2, x, "x-pm.example.com", email_convention="flast", catch_all="Yes"),
            _row(3, x, "x-pm.example.com", email_convention="first.last")]
    fake = FakeAttio([], [x], dry_run=False)
    w = Writer(fake, _Resolver(), "batch-1", dedupe_company_writes=True)
    w.plan_company_writes(rows)
    for r in rows:
        w.write_row(r)
    check("merged: one company write", [(rid, v) for obj, rid, v in fake.merges
                                        if obj == "companies"],
          [("co-x", {"source_list": "batch-1", "email_convention": "flast", "catch_all": "Yes"})])
    check("merged: stats", (w.stats.companies_updated, w.stats.companies_repeated,
                            w.stats.companies_unchanged), (1, 2, 0))
    check("merged: filled counted once per company", w.stats.filled.get("source_list"), 1)
    check("merged: every person still linked to the company",
          [c["company"][0]["target_record_id"] for o, c in fake.creates if o == "people"],
          ["co-x", "co-x", "co-x"])

    fake = FakeAttio([], [x], dry_run=False)
    w = Writer(fake, _Resolver(), "batch-1", overwrite=True, dedupe_company_writes=True)
    rows = [_row(1, x, "x-pm.example.com", email_convention="flast"),
            _row(2, x, "x-pm.example.com", email_convention="first.last")]
    w.plan_company_writes(rows)
    for r in rows:
        w.write_row(r)
    writes = [v for obj, _, v in fake.merges if obj == "companies"]
    check("overwrite: one write, the last row's value (each row overwrote the one before)",
          [v.get("email_convention") for v in writes], ["first.last"])

    fake = FakeAttio([], [x], dry_run=False)
    w = Writer(fake, _Resolver(), "batch-1", dedupe_company_writes=False)
    rows = [_row(1, x, "x-pm.example.com"), _row(2, x, "x-pm.example.com", catch_all="Yes")]
    w.plan_company_writes(rows)
    for r in rows:
        w.write_row(r)
    check("off: one write per row, today's values",
          [v for obj, _, v in fake.merges if obj == "companies"],
          [{"source_list": "batch-1"}, {"source_list": "batch-1", "catch_all": "Yes"}])


def test_writer_env_switch() -> None:
    fake = FakeAttio([], [], dry_run=True)
    for value, want in ((None, True), ("1", True), ("0", False), ("false", False),
                        ("off", False), ("no", False), ("yes", True)):
        with _env(DEDUPE_COMPANY_WRITES=value):
            got = Writer(fake, _Resolver(), "b").dedupe_company_writes
        check(f"DEDUPE_COMPANY_WRITES={value!r}", got, want)


def test_writer_lazy_without_plan() -> None:
    """No plan (pipeline.py, referrals.py): a later row writes only a slug no
    earlier row carried, and a row with nothing new writes nothing."""
    x = _co("co-x", "x-pm.example.com")
    fake = FakeAttio([], [x], dry_run=False)
    w = Writer(fake, _Resolver(), "b", dedupe_company_writes=True)
    for r in (_row(1, x, "x-pm.example.com"), _row(2, x, "x-pm.example.com", catch_all="Yes"),
              _row(3, x, "x-pm.example.com", catch_all="No")):
        w.write_row(r)
    check("lazy: the new slug only, once", [v for obj, _, v in fake.merges if obj == "companies"],
          [{"source_list": "b"}, {"catch_all": "Yes"}])
    check("lazy: the third row repeats", w.stats.companies_repeated, 1)


def test_writer_failed_write_retried_by_next_row() -> None:
    x = _co("co-x", "x-pm.example.com")
    fake = FakeAttio([], [x], dry_run=False, fail_merge_ids={"co-x"})
    w = Writer(fake, _Resolver(), "b", dedupe_company_writes=True)
    rows = [_row(1, x, "x-pm.example.com"), _row(2, x, "x-pm.example.com")]
    w.plan_company_writes(rows)
    w.write_row(rows[0])
    check("failed write: the row fails", len(w.stats.failures), 1)
    fake.fail_merge_ids = set()
    w.write_row(rows[1])
    check("failed write: the next row of the company writes it",
          [v for obj, _, v in fake.merges if obj == "companies"], [{"source_list": "b"}])
    check("failed write: never counted as a repeat", w.stats.companies_repeated, 0)


def test_writer_new_company_created_once() -> None:
    """Pass 1 resolves every row before any create, so all of a new
    company's rows read as new: one create, the later rows link to it."""
    rows = [_row(1, None, "new-pm.example.com", company_name="New PM"),
            _row(2, None, "new-pm.example.com", company_name="New PM", catch_all="Yes")]
    fake = FakeAttio([], [], dry_run=False)
    w = Writer(fake, _Resolver(), "b", dedupe_company_writes=True)
    w.plan_company_writes(rows)
    for r in rows:
        w.write_row(r)
    co_creates = [v for obj, v in fake.creates if obj == "companies"]
    check("new: one company create with both rows' values", co_creates,
          [{"name": "New PM", "domains": ["new-pm.example.com"], "source_list": "b",
            "catch_all": "Yes"}])
    created_id = "new-companies-1"
    check("new: both people link to the one company",
          [v["company"][0]["target_record_id"] for obj, v in fake.creates if obj == "people"],
          [created_id, created_id])
    check("new: no update after the create", [m for m in fake.merges if m[0] == "companies"], [])
    check("new: stats", (w.stats.companies_created, w.stats.companies_repeated), (1, 1))

    dry = FakeAttio([], [], dry_run=True)
    w = Writer(dry, _Resolver(), "b", dedupe_company_writes=True)
    rows = [_row(1, None, "new-pm.example.com"), _row(2, None, "new-pm.example.com")]
    w.plan_company_writes(rows)
    for r in rows:
        w.write_row(r)
    check("new, dry: counted as one create", (w.stats.companies_created,
                                              w.stats.companies_repeated), (1, 1))

    off = FakeAttio([], [], dry_run=False)
    w = Writer(off, _Resolver(), "b", dedupe_company_writes=False)
    for r in (_row(1, None, "new-pm.example.com"), _row(2, None, "new-pm.example.com")):
        w.write_row(r)
    check("new, off: today's create per row",
          len([1 for obj, _ in off.creates if obj == "companies"]), 2)


def test_learn_domains_once_per_company() -> None:
    """Two alternate domains for one company: one PUT carrying both (each
    PUT replaces the list, so the second used to drop the first)."""
    x = _co("co-x", "x-pm.example.com")
    rows = [_row(1, x, "x-alt1.example.com"), _row(2, x, "x-alt2.example.com")]
    for r in rows:
        r.domain_mismatch = (r.company_domain, ["x-pm.example.com"])
    fake = FakeAttio([], [x], dry_run=False)
    learned, shared = Writer(fake, _Resolver(), "b", dedupe_company_writes=True).learn_domains(rows)
    check("learn: both learned", (learned, shared), (2, 0))
    check("learn: one PUT with every domain", fake.merges,
          [("companies", "co-x", {"domains": ["x-pm.example.com", "x-alt1.example.com",
                                              "x-alt2.example.com"]})])
    fake = FakeAttio([], [x], dry_run=False)
    Writer(fake, _Resolver(), "b", dedupe_company_writes=False).learn_domains(rows)
    check("learn, off: today's PUT per domain", len(fake.merges), 2)


# ------------------------------------------------------------ Attio transport

@contextlib.contextmanager
def _transport(urlopen, uniform=None):
    """Swap urlopen, time.sleep (recorded) and optionally random.uniform."""
    sleeps: list[float] = []
    real = (urllib.request.urlopen, time.sleep, random.uniform)
    urllib.request.urlopen = urlopen
    time.sleep = lambda s: sleeps.append(s)
    if uniform is not None:
        random.uniform = uniform
    try:
        yield sleeps
    finally:
        urllib.request.urlopen, time.sleep, random.uniform = real


def _client() -> Attio:
    with _env(ATTIO_RETRIES=None, ATTIO_MAX_WAIT_S=None):
        return Attio(api_key="k", dry_run=False)


def _http_error(req, code, headers=None):
    return urllib.error.HTTPError(req.full_url, code, "x", headers or {}, io.BytesIO(b"err"))


def test_retry_after_parse() -> None:
    now = 1_800_000_000.0
    date_30 = email.utils.formatdate(now + 30, usegmt=True)
    date_past = email.utils.formatdate(now - 30, usegmt=True)
    check("seconds", _retry_after_seconds("5", now=now), 5.0)
    check("seconds, fractional", _retry_after_seconds(" 1.5 ", now=now), 1.5)
    check("HTTP-date 30 s ahead", _retry_after_seconds(date_30, now=now), 30.0)
    check("HTTP-date in the past is 0", _retry_after_seconds(date_past, now=now), 0.0)
    check("negative seconds is 0", _retry_after_seconds("-3", now=now), 0.0)
    check("garbage is None", _retry_after_seconds("soon", now=now), None)
    check("absent is None", _retry_after_seconds(None, now=now), None)


def test_retry_after_date_honoured() -> None:
    """A 429 whose Retry-After is an HTTP-date waits until that time."""
    attempts = {"n": 0}
    header = email.utils.formatdate(time.time() + 10, usegmt=True)

    def urlopen(req, timeout=None):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise _http_error(req, 429, {"Retry-After": header})
        return io.BytesIO(b'{"ok": true}')

    with _transport(urlopen, uniform=lambda lo, hi: lo) as sleeps:
        a = _client()
        out = a._request("GET", "/objects/people/records/x")
    check("date form: returns the body", out, {"ok": True})
    check("date form: one sleep of about 10 s", len(sleeps) == 1 and 8.5 <= sleeps[0] <= 10.5, True)
    check("date form: the retried 429 is counted", a.throttled, 1)


def test_retry_after_jitter() -> None:
    """On top of Attio's wait: up to a quarter more, at least up to a second,
    capped at 60 s."""
    b = attio_mod._backoff_seconds
    with _transport(lambda *a, **k: None, uniform=lambda lo, hi: hi):
        check("jitter top, 4 s", b(0, 4.0), 6.0)
        check("jitter top, 0 s still spreads", b(0, 0.0), 1.0)
        check("jitter top, capped", b(0, 59.0), 60.0)
    with _transport(lambda *a, **k: None, uniform=lambda lo, hi: lo):
        check("jitter bottom is Attio's own wait", b(0, 4.0), 4.0)
    real = [b(0, 8.0) for _ in range(200)]
    check("jitter really varies, never under the wait", (min(real) >= 8.0, max(real) <= 11.0,
                                                         len(set(real)) > 1), (True, True, True))


def test_create_never_retried_after_5xx_or_timeout() -> None:
    for label, failure in (("502", lambda req: _http_error(req, 502)),
                           ("503", lambda req: _http_error(req, 503)),
                           ("timeout", lambda req: socket.timeout("timed out")),
                           ("dropped", lambda req: urllib.error.URLError("connection reset"))):
        attempts = {"n": 0}

        def urlopen(req, timeout=None, failure=failure):
            attempts["n"] += 1
            raise failure(req)

        with _transport(urlopen) as sleeps:
            a = _client()
            try:
                a.create("campaign_enrollments", {"name": "x"})
                got = "returned"
            except AttioCreateUnconfirmed as e:
                got = "unconfirmed" if "re-read" in str(e) else str(e)
        check(f"create after {label}: raises AttioCreateUnconfirmed, loudly", got, "unconfirmed")
        check(f"create after {label}: sent exactly once", attempts["n"], 1)
        check(f"create after {label}: no sleep", sleeps, [])
    check("AttioCreateUnconfirmed is an AttioError (old handlers still catch it)",
          issubclass(AttioCreateUnconfirmed, AttioError), True)


def test_create_retried_after_429() -> None:
    """A 429 means Attio refused the create, so nothing was made: retry."""
    attempts = {"n": 0}

    def urlopen(req, timeout=None):
        attempts["n"] += 1
        if attempts["n"] <= 2:
            raise _http_error(req, 429, {"Retry-After": "1"})
        return io.BytesIO(b'{"data": {"id": {"record_id": "e1"}}}')

    with _transport(urlopen, uniform=lambda lo, hi: lo) as sleeps:
        a = _client()
        out = a.create("campaign_enrollments", {"name": "x"})
    check("create after 429: made on the third try", (out, attempts["n"]),
          ({"data": {"id": {"record_id": "e1"}}}, 3))
    check("create after 429: honours Retry-After", sleeps, [1.0, 1.0])
    check("create after 429: both counted as throttled", a.throttled, 2)


def test_reads_and_updates_keep_retrying() -> None:
    for method, path in (("POST", "/objects/people/records/query"),
                         ("GET", "/objects/companies/records/c1"),
                         ("PUT", "/objects/companies/records/c1"),
                         ("PATCH", "/objects/people/records/p1"),
                         ("POST", "/lists/L/entries/query")):
        for label, failure in (("502", lambda req: _http_error(req, 502)),
                               ("timeout", lambda req: socket.timeout("timed out"))):
            attempts = {"n": 0}

            def urlopen(req, timeout=None, failure=failure):
                attempts["n"] += 1
                if attempts["n"] == 1:
                    raise failure(req)
                return io.BytesIO(b'{"ok": true}')

            with _transport(urlopen, uniform=lambda lo, hi: lo):
                out = _client()._request(method, path, {} if method != "GET" else None)
            check(f"{method} {path} after {label}: retried and returned",
                  (out, attempts["n"]), ({"ok": True}, 2))


def test_5xx_not_counted_as_throttled() -> None:
    attempts = {"n": 0}

    def urlopen(req, timeout=None):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise _http_error(req, 500)
        return io.BytesIO(b'{"ok": true}')

    with _transport(urlopen, uniform=lambda lo, hi: lo):
        a = _client()
        a._request("GET", "/objects/people/records/x")
    check("a 5xx retry is not a throttle", a.throttled, 0)


TESTS = (
    test_cli_one_company_write_each, test_cli_dry_run_counts_like_apply,
    test_pipeline_one_company_write_each,
    test_writer_merged_values_once, test_writer_env_switch, test_writer_lazy_without_plan,
    test_writer_failed_write_retried_by_next_row, test_writer_new_company_created_once,
    test_learn_domains_once_per_company,
    test_retry_after_parse, test_retry_after_date_honoured, test_retry_after_jitter,
    test_create_never_retried_after_5xx_or_timeout, test_create_retried_after_429,
    test_reads_and_updates_keep_retrying, test_5xx_not_counted_as_throttled,
)


def main() -> int:
    for t in TESTS:
        try:
            t()
        except Exception as e:  # one crash must not hide the rest
            FAILURES.append(f"{t.__name__} raised {e.__class__.__name__}: {e}")
    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} bank + Attio speed-up tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
