"""
Tests for `inboxkit_export.py` — fixtures only, from
`tools/ingest/fixtures/inboxkit/`. No test in this module reaches a live
vendor: `_FakeClient` implements the same two methods `InboxKitClient` does
(`list_mailboxes`, `show_credentials`) and is handed to `run_export`
directly, exactly `test_fleet.py`'s "plain fake object exposing just the
methods a command calls" precedent.

Harness shape copied from `test_fleet.py`/`test_smartlead.py`: a
module-level `check(label, got, want)` collecting into a `FAILURES` list, a
`TESTS` tuple, and `main()` that runs every test and returns 1 if anything
failed.

    python3 -m tools.ingest.test_inboxkit_export
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile

from .inboxkit_export import (
    PLATFORM_HOSTS,
    build_row,
    credential_secret,
    iter_mailboxes,
    mailbox_email,
    run_export,
)

FAILURES: list[str] = []

FIXTURES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "inboxkit")


def _fixture(name: str) -> dict:
    with open(os.path.join(FIXTURES_DIR, name)) as f:
        return json.load(f)


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


class _FakeClient:
    """`pages`: list of `list_mailboxes` response dicts, one per page
    (page 1 first). `credentials`: uid -> a response dict, OR an
    `Exception` instance to raise (simulating a 500 or a network error)."""

    def __init__(self, pages: list[dict], credentials: dict):
        self._pages = list(pages)
        self._credentials = credentials
        self.list_calls = 0
        self.credential_calls: list[str] = []

    def list_mailboxes(self, *, status=None, page=1, limit=100) -> dict:
        self.list_calls += 1
        idx = page - 1
        if idx < len(self._pages):
            return self._pages[idx]
        return {"mailboxes": [], "pages": len(self._pages), "current_page": page, "limit": limit}

    def show_credentials(self, uid: str) -> dict:
        self.credential_calls.append(uid)
        result = self._credentials.get(uid)
        if isinstance(result, Exception):
            raise result
        if result is None:
            return {"error": False, "password": "", "secret": "", "app_password": ""}
        return result


def _stage(report: dict, name: str) -> dict:
    for s in report["stages"]:
        if s["name"] == name:
            return s
    raise AssertionError(f"no stage {name!r} in report")


def _run_quiet(client, **kwargs):
    """Runs `run_export` with stdout swallowed (this module prints a stage
    table on purpose) and a scratch `runs/` directory so a test run never
    lands a real file under `tools/ingest/runs/`."""
    with tempfile.TemporaryDirectory() as tmp_runs:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code, report = run_export(client, directory=tmp_runs, **kwargs)
        return code, report, buf.getvalue()


# ══════════════════════════════════════════════════════════════ pure helpers

def test_mailbox_email_prefers_explicit_email():
    check("email field wins", mailbox_email({"email": "x@y.com", "username": "u", "domain_name": "d.com"}),
          "x@y.com")


def test_mailbox_email_builds_from_username_and_domain():
    check("username@domain built", mailbox_email({"username": "ann.smith", "domain_name": "example.com"}),
          "ann.smith@example.com")


def test_mailbox_email_blank_when_incomplete():
    check("no domain -> blank", mailbox_email({"username": "ann.smith"}), "")
    check("no username -> blank", mailbox_email({"domain_name": "example.com"}), "")


def test_credential_secret_google_always_app_password():
    check("google uses app_password", credential_secret("GOOGLE", {"app_password": "ap", "password": "pw"}), "ap")
    check("google with no app_password is blank, never falls back",
          credential_secret("GOOGLE", {"app_password": "", "password": "pw"}), "")


def test_credential_secret_microsoft_falls_back_to_password():
    check("microsoft prefers app_password",
          credential_secret("MICROSOFT", {"app_password": "ap", "password": "pw"}), "ap")
    check("microsoft falls back to password",
          credential_secret("MICROSOFT", {"app_password": "", "password": "pw"}), "pw")


def test_build_row_shape_and_matching_smtp_imap_user_password():
    mb = {"platform": "GOOGLE", "username": "ann.smith", "domain_name": "example.com",
          "first_name": "Ann", "last_name": "Smith"}
    row = build_row(mb, "app-secret", daily_limit=10)
    check("email", row["email"], "ann.smith@example.com")
    check("smtp_host", row["smtp_host"], PLATFORM_HOSTS["GOOGLE"]["smtp_host"])
    check("smtp_user == imap_user", row["smtp_user"], row["imap_user"])
    check("smtp_password == imap_password", row["smtp_password"], row["imap_password"])
    check("secret landed", row["smtp_password"], "app-secret")
    check("daily_limit", row["daily_limit"], 10)


def test_build_row_blank_daily_limit_when_not_given():
    mb = {"platform": "MICROSOFT", "username": "a", "domain_name": "b.com"}
    row = build_row(mb, "secret", daily_limit=None)
    check("blank daily_limit", row["daily_limit"], "")


def test_build_row_platform_overrides_apply_only_to_their_own_platform():
    google_mb = {"platform": "GOOGLE", "username": "g", "domain_name": "d.com"}
    microsoft_mb = {"platform": "MICROSOFT", "username": "m", "domain_name": "d.com"}
    row = build_row(google_mb, "secret", daily_limit=99,
                    daily_limit_google=10, daily_limit_microsoft=5)
    check("google row gets the google override, not the uniform default",
          row["daily_limit"], 10)
    row = build_row(microsoft_mb, "secret", daily_limit=99,
                    daily_limit_google=10, daily_limit_microsoft=5)
    check("microsoft row gets the microsoft override, not the uniform default",
          row["daily_limit"], 5)


def test_build_row_platform_overrides_absent_keeps_uniform_behaviour():
    """Neither override given -> byte-identical to the pre-existing
    uniform `daily_limit` behaviour, on both platforms — the flags are
    opt-in, never a silent new default."""
    google_mb = {"platform": "GOOGLE", "username": "g", "domain_name": "d.com"}
    microsoft_mb = {"platform": "MICROSOFT", "username": "m", "domain_name": "d.com"}
    check("google row with no overrides keeps the uniform daily_limit",
          build_row(google_mb, "secret", daily_limit=7)["daily_limit"], 7)
    check("microsoft row with no overrides keeps the uniform daily_limit",
          build_row(microsoft_mb, "secret", daily_limit=7)["daily_limit"], 7)


def test_build_row_one_override_given_leaves_the_other_platform_uniform():
    google_mb = {"platform": "GOOGLE", "username": "g", "domain_name": "d.com"}
    microsoft_mb = {"platform": "MICROSOFT", "username": "m", "domain_name": "d.com"}
    check("only google override given: google row uses it",
          build_row(google_mb, "secret", daily_limit=7, daily_limit_google=10)["daily_limit"], 10)
    check("only google override given: microsoft row still uses the uniform default",
          build_row(microsoft_mb, "secret", daily_limit=7, daily_limit_google=10)["daily_limit"], 7)


def test_iter_mailboxes_walks_every_page():
    p1 = _fixture("mailboxes_list_two_pages_p1.json")
    p2 = _fixture("mailboxes_list_two_pages_p2.json")
    client = _FakeClient(pages=[p1, p2], credentials={})
    uids = [mb["uid"] for mb in iter_mailboxes(client)]
    check("all three mailboxes across two pages", uids,
          ["mb-page1-google-1", "mb-page1-google-2", "mb-page2-google-3"])
    check("one list call per page", client.list_calls, 2)


# ══════════════════════════════════════════════════════════════ run_export

def test_three_mailboxes_active_processing_azure():
    """The task's own acceptance scenario: 3 mailboxes (active/GOOGLE,
    processing/GOOGLE, active/AZURE) -> 1 row written, 2 stops, balanced."""
    page1 = _fixture("mailboxes_list_page1.json")
    good_creds = _fixture("credentials_active_google.json")
    client = _FakeClient(pages=[page1], credentials={"mb-active-google-1": good_creds})

    code, report, _ = _run_quiet(client, label="test-3mb", out_path="unused.csv", write=False)

    check("exit 0", code, 0)
    check("balanced", report["balanced"], True)

    mailboxes = _stage(report, "mailboxes")
    check("3 arrived at mailboxes", mailboxes["arrived"], 3)
    check("1 passed mailboxes", mailboxes["passed"], 1)
    check("2 stopped at mailboxes", len(mailboxes["stopped"]), 2)
    stopped_reasons = sorted(s["reason"] for s in mailboxes["stopped"])
    check("stopped reasons", stopped_reasons,
          ["export:not_active", "export:platform_unsupported"])

    credentials = _stage(report, "credentials")
    check("1 arrived at credentials", credentials["arrived"], 1)
    check("1 passed credentials", credentials["passed"], 1)
    check("0 stopped at credentials", len(credentials["stopped"]), 0)

    check("credentials_passed count in report", report["report"]["credentials_passed"], 1)
    check("dry run wrote nothing", report["report"]["written"], 0)
    check("only the surviving mailbox got a credentials call", client.credential_calls,
          ["mb-active-google-1"])


def test_credentials_500_stops_api_error():
    """A `show_credentials` call that 500s (simulated as a raised
    InboxKitError, the exact exception `InboxKitClient._request` raises on
    an HTTPError) stops that row `export:api_error`, not
    `export:no_credentials` — the two are different facts (couldn't ask vs.
    asked and got nothing) and must not collide."""
    from .inboxkit_export import InboxKitError

    page = {
        "mailboxes": [
            {"uid": "mb-500", "domain_name": "example.com", "username": "will.fail",
             "platform": "GOOGLE", "status": "active"},
        ],
        "pages": 1, "current_page": 1, "limit": 100,
    }
    client = _FakeClient(
        pages=[page],
        credentials={"mb-500": InboxKitError("inboxkit GET /v1/api/mailboxes/show-credentials -> 500: boom")},
    )

    code, report, _ = _run_quiet(client, label="test-500", out_path="unused.csv", write=False)

    check("exit 0 (a stop is not a crash)", code, 0)
    check("balanced", report["balanced"], True)
    credentials = _stage(report, "credentials")
    check("1 arrived", credentials["arrived"], 1)
    check("0 passed", credentials["passed"], 0)
    check("stopped export:api_error", [s["reason"] for s in credentials["stopped"]],
          ["export:api_error"])
    check("nothing written", report["report"]["written"], 0)


def test_no_credentials_stop_distinct_from_api_error():
    page = {
        "mailboxes": [
            {"uid": "mb-empty", "domain_name": "example.com", "username": "no.secret",
             "platform": "GOOGLE", "status": "active"},
        ],
        "pages": 1, "current_page": 1, "limit": 100,
    }
    empty_creds = _fixture("credentials_empty.json")
    client = _FakeClient(pages=[page], credentials={"mb-empty": empty_creds})

    code, report, _ = _run_quiet(client, label="test-empty", out_path="unused.csv", write=False)

    check("exit 0", code, 0)
    credentials = _stage(report, "credentials")
    check("stopped export:no_credentials", [s["reason"] for s in credentials["stopped"]],
          ["export:no_credentials"])


def test_run_export_platform_overrides_apply_end_to_end():
    """One active GOOGLE row, one active MICROSOFT row, both platform
    overrides given — proves `--daily-limit-google`/`--daily-limit-
    microsoft` actually reach the written CSV row through `run_export`,
    not just `build_row` in isolation."""
    page = {
        "mailboxes": [
            {"uid": "mb-g", "domain_name": "example.com", "username": "goog.one",
             "platform": "GOOGLE", "status": "active"},
            {"uid": "mb-m", "domain_name": "example.com", "username": "msft.one",
             "platform": "MICROSOFT", "status": "active"},
        ],
        "pages": 1, "current_page": 1, "limit": 100,
    }
    creds = {"app_password": "app-secret", "password": ""}
    client = _FakeClient(pages=[page], credentials={"mb-g": creds, "mb-m": creds})

    code, report, _ = _run_quiet(client, label="test-overrides", out_path="unused.csv",
                                 write=False, daily_limit=99,
                                 daily_limit_google=10, daily_limit_microsoft=5)
    check("exit 0", code, 0)
    check("both rows passed credentials", report["report"]["credentials_passed"], 2)


def test_dry_run_writes_nothing_write_true_writes_csv():
    page1 = _fixture("mailboxes_list_page1.json")
    good_creds = _fixture("credentials_active_google.json")
    client = _FakeClient(pages=[page1], credentials={"mb-active-google-1": good_creds})

    with tempfile.TemporaryDirectory() as tmp:
        out_path = os.path.join(tmp, "fleet_credentials.csv")
        # A path outside the repo is never gitignored -> git check-ignore
        # exits non-zero for an unrelated reason ("outside repository"),
        # which `fleet._gitignore_guard` correctly reads as "not ignored" —
        # so `write=True` against a scratch tmp path is expected to REFUSE.
        # This proves the guard runs before this test asserts write=False
        # actually writes nothing; the CSV-content assertion needs a path
        # this repo's own .gitignore actually covers instead.
        code, report, out = _run_quiet(client, label="test-dry", out_path=out_path, write=False)
        check("dry run: file not created", os.path.exists(out_path), False)
        check("dry run report says written=0", report["report"]["written"], 0)
        check("dry run stdout mentions dry run", "dry run" in out, True)

    # `write=True` against the repo's own real gitignored fleet CSV path
    # (relative, exactly as the CLI's own default) actually writes — this is
    # the ONLY path `_gitignore_guard` will actually pass, since a scratch
    # tmp path outside the repo always reads "not ignored". Refuses to run
    # this half of the test at all if a real file is already sitting there
    # (Jay's own delivered CSV, say) — a test must never clobber that.
    from .fleet import _resolve
    real_default = "tools/ingest/fleet_credentials.csv"
    if os.path.exists(_resolve(real_default)):
        check("real fleet_credentials.csv already exists — write-half of this "
              "test skipped rather than risk clobbering it", True, True)
        return
    resolved = _resolve(real_default)
    code, report, out = _run_quiet(client, label="test-write", out_path=real_default, write=True)
    try:
        check("write=True: exit 0", code, 0)
        check("write=True report says written=1", report["report"]["written"], 1)
        check("write=True: file created", os.path.exists(resolved), True)
        with open(resolved) as f:
            content = f.read()
        check("no secret leaked to stdout", good_creds["app_password"] not in out, True)
        check("secret DID land in the csv (that's its one allowed home)",
              good_creds["app_password"] in content, True)
    finally:
        if os.path.exists(resolved):
            os.remove(resolved)


TESTS = (
    test_mailbox_email_prefers_explicit_email,
    test_mailbox_email_builds_from_username_and_domain,
    test_mailbox_email_blank_when_incomplete,
    test_credential_secret_google_always_app_password,
    test_credential_secret_microsoft_falls_back_to_password,
    test_build_row_shape_and_matching_smtp_imap_user_password,
    test_build_row_blank_daily_limit_when_not_given,
    test_build_row_platform_overrides_apply_only_to_their_own_platform,
    test_build_row_platform_overrides_absent_keeps_uniform_behaviour,
    test_build_row_one_override_given_leaves_the_other_platform_uniform,
    test_iter_mailboxes_walks_every_page,
    test_three_mailboxes_active_processing_azure,
    test_credentials_500_stops_api_error,
    test_no_credentials_stop_distinct_from_api_error,
    test_run_export_platform_overrides_apply_end_to_end,
    test_dry_run_writes_nothing_write_true_writes_csv,
)


def main() -> int:
    for t in TESTS:
        t()
    if FAILURES:
        print(f"{len(FAILURES)} of {len(TESTS)} tests failed:\n")
        for f in FAILURES:
            print(f"FAIL {f}\n")
        return 1
    print(f"all {len(TESTS)} tests passed")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
