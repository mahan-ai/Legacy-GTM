"""
Tests for WP13's `fleet.py` — connect, warm, report, oauth-status. Fixtures
only, from `tools/ingest/fixtures/wp13-*`. No test in this module may reach
a live vendor: every provider here is either a plain fake object exposing
just the methods a command calls, or a real `SmartleadProvider(api_key="",
dry_run=...)` with `_request` replaced by `_Recorder` BEFORE any
real-looking key is ever set on it — `test_provider.py`'s isolation bug
(ledger 2026-09-16 07:30) is the precedent for that ordering.

Harness shape copied from `test_smartlead.py`: a module-level `check(label,
got, want)` collecting into a `FAILURES` list, a `TESTS` tuple, and `main()`
that runs every test and returns 1 if anything failed.

    python3 -m tools.ingest.test_fleet
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sys
import tempfile

from . import fleet
from .fleet import (
    CREDENTIAL_COLUMNS,
    DEFAULT_WARMUP_CONFIG,
    FLEET_REASONS,
    LINKEDIN_DAILY_LIMIT_PER_SEAT,
    REQUIRED_BCC,
    SECRET_COLUMNS,
    cmd_bcc,
    cmd_connect,
    cmd_limits,
    cmd_oauth_status,
    cmd_report,
    cmd_seats,
    cmd_warm,
    credentials_body,
    imap_mismatch,
    load_config,
    oauth_diff,
    platform_of,
    ramp_limit,
    read_credentials,
    reputation_ok,
    row_problem,
    safe_row,
    smartlead_pool,
    smtp_type,
    warmup_ready,
)
from .provider import Account, Campaign
from .smartlead import SmartleadError, SmartleadProvider, to_account
from .test_run_isolation import isolated_runs, real_runs_snapshot

FAILURES: list[str] = []
_REACHED_CODES: set[str] = set()


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


def fpath(name: str) -> str:
    return os.path.join(FIXTURES_DIR, name)


def fx(name: str):
    with open(fpath(name)) as f:
        return json.load(f)


PASSWORD_VALUE = "REDACTED-FIXTURE"


def _record_stops(report: dict) -> None:
    """Folds every stop code a report actually emitted into the module-level
    reachability set `test_every_fleet_reason_code_is_reachable` checks
    against at the end — the model is test_preflight's
    `test_gate_fixture_all_codes_reachable`."""
    for stage in report.get("stages", []):
        for stop in stage.get("stopped", []):
            _REACHED_CODES.add(stop["reason"])


@contextlib.contextmanager
def _captured():
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        yield out, err


# ---------------------------------------------------------------- fake providers

class _FakeAccountsProvider:
    """The minimum a command needs when the test only cares about
    `.accounts()` and never exercises a write path — `oauth-status` and
    some `report` scenarios."""

    def __init__(self, accounts: dict[str, Account]):
        self._accounts = accounts

    def accounts(self, *, warmup_stats: bool = True):
        return self._accounts


def _accounts_from_raw(raw_rows: list[dict], warmup: dict[str, dict] | None = None) -> dict[str, Account]:
    warmup = warmup or {}
    out = {}
    for raw in raw_rows:
        email = (raw.get("from_email") or "").strip().lower()
        out[email] = to_account(raw, warmup.get(email))
    return out


class _Recorder:
    """A `_request(method, path, body=None, params=None)` stub for a real
    `SmartleadProvider`, built around one mutable fixture-shaped accounts
    list — a connected mailbox really does show up in the next
    `accounts()` read, exactly like the live API. Every call lands on
    `.calls` so a test can assert method/path directly."""

    def __init__(self, accounts_raw: list[dict], warmup: dict[str, dict] | None = None,
                fail_emails: tuple[str, ...] = (), fail_message: str | None = None,
                bcc_fail_emails: tuple[str, ...] = (), warmup_fail_ids: tuple[int, ...] = (),
                bcc_overwrite_emails: tuple[str, ...] = (),
                limits_fail_emails: tuple[str, ...] = ()):
        self.accounts_raw = [dict(a) for a in accounts_raw]
        self.warmup = dict(warmup or {})
        self.fail_emails = set(fail_emails)
        self.fail_message = fail_message or "smartlead 500: mailbox rejected, DNS not verified"
        self.bcc_fail_emails = set(bcc_fail_emails)
        self.warmup_fail_ids = set(warmup_fail_ids)
        # `set_daily_limit`'s own update-route failure, kept distinct from
        # `bcc_fail_emails` even though both hit the same route — a test
        # reading this recorder's constructor should see which write it's
        # simulating failing, not guess from an unrelated bcc-named flag.
        self.limits_fail_emails = set(limits_fail_emails)
        # Simulates `/email-accounts/save` being a full-object UPSERT rather
        # than a merge — the exact live-semantics question the WP13 review
        # flagged as unproven. Every OTHER account in this recorder keeps
        # the (currently assumed) merge behaviour; only emails named here
        # get the destructive one, so a test can prove fleet.py's own
        # corruption detector catches it without making every other test in
        # this module simulate a bug nobody has confirmed generally.
        self.bcc_overwrite_emails = set(bcc_overwrite_emails)
        self.calls: list[tuple[str, str, object, object]] = []
        self._next_id = 1 + max((a.get("id", 0) for a in self.accounts_raw), default=1000)

    def _by_id(self, acct_id):
        for a in self.accounts_raw:
            if a.get("id") == acct_id:
                return a
        return None

    def _email_for_id(self, acct_id):
        a = self._by_id(acct_id)
        return (a or {}).get("from_email")

    def __call__(self, method, path, body=None, params=None):
        self.calls.append((method, path, body, params))

        if method == "GET" and path == "/email-accounts/":
            return list(self.accounts_raw)

        m = re.match(r"^/email-accounts/(\d+)/warmup-stats$", path)
        if method == "GET" and m:
            email = self._email_for_id(int(m.group(1)))
            return self.warmup.get(email, {})

        if method == "POST" and path == "/email-accounts/save":
            email = (body.get("from_email") or "").strip().lower()
            if email in self.fail_emails:
                raise SmartleadError(self.fail_message)
            new_id = self._next_id
            self._next_id += 1
            row = dict(body)
            row["id"] = new_id
            row["from_email"] = email
            row.setdefault("is_suspended", False)
            row.setdefault("warmup_status", "ACTIVE")
            self.accounts_raw.append(row)
            return row

        # `set_account_bcc`'s FIXED route (2026-09-18) — the dedicated
        # `POST /email-accounts/{id}` update endpoint, never `/save`. Real
        # Smartlead documents this as a partial merge ("all fields
        # optional... omitted fields remain unchanged"), so the default
        # behaviour here is a real merge (`acct.update(body)`) —
        # `bcc_overwrite_emails` still simulates the OLD full-upsert bug on
        # this route so `fleet._blanked_by_write`'s generic corruption
        # detector stays regression-locked even though the route it was
        # built to defend against has moved.
        m = re.match(r"^/email-accounts/(\d+)$", path)
        if method == "POST" and m:
            acct_id = int(m.group(1))
            acct = self._by_id(acct_id)
            if acct is None:
                raise SmartleadError(f"smartlead: email account {acct_id} not found")
            email = acct.get("from_email")
            if email in self.bcc_fail_emails:
                raise SmartleadError(f"smartlead: bcc write refused for {email}, mailbox locked")
            if email in self.limits_fail_emails and "message_per_day" in body:
                raise SmartleadError(f"smartlead: daily limit write refused for {email}, mailbox locked")
            if email in self.bcc_overwrite_emails:
                # The bug under test: the route replaces the WHOLE stored
                # object with the posted body, blanking every field the
                # partial body didn't carry — smtp_host, smtp_user,
                # first_name, everything. `email`/`id` survive (the route
                # still resolves the row by id and the account's address
                # doesn't disappear) specifically so `set_account_bcc`'s
                # OWN bcc-only, email-keyed read-back still passes —
                # proving that check alone cannot catch this, only a
                # broader one can.
                idx = self.accounts_raw.index(acct)
                self.accounts_raw[idx] = {**body, "id": acct_id, "from_email": email}
                return {"ok": True}
            acct.update(body)
            # Every fixture account in this module carries its daily cap
            # under `max_email_per_day` (the field every real GET row in
            # this repo has ever shown) — `to_account.daily_limit` checks
            # that key FIRST, so a bare `acct.update({"message_per_day":
            # N})` alone would leave `daily_limit` reading the OLD value on
            # the next `accounts()` call even though the write landed,
            # breaking `fleet limits`' own idempotency check. Mirroring it
            # here simulates Smartlead's real GET actually reflecting the
            # write, exactly like `set_daily_limit`'s own dual-key
            # read-back already tolerates either spelling landing.
            if "message_per_day" in body:
                acct["max_email_per_day"] = body["message_per_day"]
            return {"ok": True}

        m = re.match(r"^/email-accounts/(\d+)/warmup$", path)
        if method == "POST" and m:
            acct_id = int(m.group(1))
            if acct_id in self.warmup_fail_ids:
                raise SmartleadError("smartlead warmup refused: mailbox not yet DNS-verified")
            return {"ok": True}

        raise AssertionError(f"_Recorder: no route mapped for {method} {path}")


def _provider(recorder: _Recorder, *, dry_run: bool = False) -> SmartleadProvider:
    """A real `SmartleadProvider` with `_request` swapped in BEFORE any
    real-looking key lands on it."""
    p = SmartleadProvider(api_key="", dry_run=dry_run)
    p._request = recorder
    p.api_key = "fixture-key"
    return p


_BCC_ROUTE_RE = re.compile(r"^/email-accounts/(\d+)$")


def _bcc_calls(calls) -> list[tuple[int, dict]]:
    """`set_account_bcc`'s FIXED route (2026-09-18): `POST
    /email-accounts/{id}` with a body carrying only `{"bcc": ...}` — never
    `/email-accounts/save`, and the id rides in the PATH now, not the
    body. Returns `[(id, body), ...]` for every call matching that shape."""
    out = []
    for method, path, body, _params in calls:
        if method != "POST" or not body or set(body.keys()) != {"bcc"}:
            continue
        m = _BCC_ROUTE_RE.match(path)
        if m:
            out.append((int(m.group(1)), body))
    return out


# ---------------------------------------------------------------- WPL4 unit B: LinkedIn seats

class _FakeHeyReach:
    """Duck-typed on exactly the three methods `fleet.seat_rows`/`cmd_seats`
    call — `.accounts()`, `.campaigns()`, `._request(method, path,
    body=None, params=None)` — driven by the two `wpl4-heyreach-*` fixture
    files by default. Never reaches the network. `self.calls` records every
    call as `('accounts',)` / `('campaigns',)` / `('_request', method,
    path)` so a test can assert the only reads made were the three allowed
    ones (`li_account/GetAll`, `campaign/GetAll`, `stats/GetOverallStats`,
    represented here by the Protocol methods plus the one raw path)."""

    def __init__(self, *, seats: dict | None = None, stats: dict | None = None,
                campaign_ids: tuple[str, ...] = ("502268",),
                accounts_error: str | None = None,
                campaigns_error: str | None = None,
                stats_error: str | None = None):
        self._seats = seats if seats is not None else fx("wpl4-heyreach-seats.json")
        self._stats = stats if stats is not None else fx("wpl4-heyreach-stats.json")
        self._campaign_ids = list(campaign_ids)
        self._accounts_error = accounts_error
        self._campaigns_error = campaigns_error
        self._stats_error = stats_error
        self.calls: list[tuple] = []

    def accounts(self) -> dict[str, Account]:
        self.calls.append(("accounts",))
        if self._accounts_error is not None:
            raise RuntimeError(self._accounts_error)
        out: dict[str, Account] = {}
        for item in self._seats.get("items", []):
            email = (item.get("emailAddress") or "").strip().lower()
            out[email] = Account(
                email=email,
                from_name=f"{item.get('firstName', '')} {item.get('lastName', '')}".strip(),
                healthy=bool(item.get("authIsValid")),
                daily_limit=0,
                warmed=False,
                bcc=(),
                raw=dict(item),
            )
        return out

    def campaigns(self) -> list[Campaign]:
        self.calls.append(("campaigns",))
        if self._campaigns_error is not None:
            raise RuntimeError(self._campaigns_error)
        return [Campaign(id=cid) for cid in self._campaign_ids]

    def _request(self, method, path, body=None, params=None):
        self.calls.append(("_request", method, path))
        if self._stats_error is not None:
            raise RuntimeError(self._stats_error)
        if method == "POST" and path == "/stats/GetOverallStats":
            account_ids = (body or {}).get("accountIds") or []
            seat_id = str(account_ids[0]) if account_ids else None
            return self._stats.get(
                seat_id, {"overallStats": {"connectionsSent": 0, "messagesSent": 0}})
        raise AssertionError(f"_FakeHeyReach: no route mapped for {method} {path}")


def test_seats_two_of_three_connected_ready():
    fake = _FakeHeyReach()
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_seats(provider=fake, directory=tmp)
        _record_stops(report)
    summary = report["report"]["summary"]
    check("summary reads ready=True (2 of 3 connected)", summary["ready"], True)
    check("summary connected count is 2", summary["connected"], 2)
    seats_stage = next(s for s in report["stages"] if s["name"] == "seats")
    check("4 rows arrived (quorum + 3 seats)", seats_stage["arrived"], 4)
    check("3 rows pass (quorum + 2 connected seats)", seats_stage["passed"], 3)
    check("1 row stops (the unhealthy seat)", len(seats_stage["stopped"]), 1)
    check("the stopped row is the stale/unhealthy seat, prep:seat_disconnected",
          next(s["reason"] for s in seats_stage["stopped"]
               if s["id"] == "stale@naironai.com"),
          "prep:seat_disconnected")
    check("cmd_seats exits 0", code, 0)
    check("report balanced", report["balanced"], True)


def test_seats_one_connected_stops_missing():
    seats = {"totalCount": 1, "items": [{
        "id": 210622, "emailAddress": "lukaericba@gmail.com", "firstName": "Luka",
        "lastName": "Erić", "profileUrl": "https://www.linkedin.com/in/lukaeric",
        "authIsValid": True,
    }]}
    fake = _FakeHeyReach(seats=seats)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_seats(provider=fake, directory=tmp)
        _record_stops(report)
    check("ready is False with only 1 connected seat", report["report"]["summary"]["ready"], False)
    seats_stage = next(s for s in report["stages"] if s["name"] == "seats")
    check("quorum row stops prep:seat_missing",
          next(s["reason"] for s in seats_stage["stopped"] if s["id"] == "seat_quorum"),
          "prep:seat_missing")
    check("cmd_seats still exits 0 (a legitimate stop, not a bug)", code, 0)
    check("report balanced", report["balanced"], True)


def test_seats_empty_list_stops_missing_and_names_the_ui_crosscheck():
    fake = _FakeHeyReach(seats={"totalCount": 0, "items": []})
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_seats(provider=fake, directory=tmp)
        _record_stops(report)
    seats_stage = next(s for s in report["stages"] if s["name"] == "seats")
    check("exactly 1 row arrives (the quorum row alone)", seats_stage["arrived"], 1)
    quorum_stop = next(s for s in seats_stage["stopped"] if s["id"] == "seat_quorum")
    check("quorum stops prep:seat_missing", quorum_stop["reason"], "prep:seat_missing")
    check("the detail mentions the HeyReach UI cross-check",
          "HeyReach UI" in quorum_stop["detail"], True)
    check("the detail names the 2026-09-16 contradiction (seat 210622)",
          "210622" in quorum_stop["detail"], True)
    check("cmd_seats exits 0", code, 0)


def test_seats_unreadable_accounts_carries_vendor_text_verbatim():
    vendor_text = "HeyReach 503: li_account/GetAll temporarily unavailable"
    fake = _FakeHeyReach(accounts_error=vendor_text)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_seats(provider=fake, directory=tmp)
        _record_stops(report)
    seats_stage = next(s for s in report["stages"] if s["name"] == "seats")
    check("exactly 1 row arrives (accounts() never got far enough to list seats)",
          seats_stage["arrived"], 1)
    quorum_stop = next(s for s in seats_stage["stopped"] if s["id"] == "seat_quorum")
    check("quorum stops prep:seat_unreadable, not prep:seat_missing",
          quorum_stop["reason"], "prep:seat_unreadable")
    check("the vendor text appears verbatim in the detail",
          quorum_stop["detail"], vendor_text)
    check("cmd_seats exits 0 (an honest, balanced report)", code, 0)


def test_seats_seat_at_limit_is_flagged_over_limit():
    fake = _FakeHeyReach()  # 210999 sends 40, assumed daily_limit 40
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_seats(provider=fake, directory=tmp)
        _record_stops(report)
    seats_stage = next(s for s in report["stages"] if s["name"] == "seats")
    check("210999's row is flagged prep:seat_over_limit",
          any(f["id"] == "mahan@naironai.com" and f["reason"] == "prep:seat_over_limit"
              for f in seats_stage["flags"]), True)


def test_seats_vendor_limit_absent_falls_back_to_ours():
    fake = _FakeHeyReach()
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_seats(provider=fake, directory=tmp)
        _record_stops(report)
    rows = {r["email"]: r for r in report["report"]["seats"]}
    row = rows["lukaericba@gmail.com"]
    check("daily_limit falls back to LINKEDIN_DAILY_LIMIT_PER_SEAT",
          row["daily_limit"], LINKEDIN_DAILY_LIMIT_PER_SEAT)
    check("limit_source reads 'ours'", row["limit_source"], "ours")
    seats_stage = next(s for s in report["stages"] if s["name"] == "seats")
    check("the row is flagged prep:seat_limit_assumed",
          any(f["id"] == "lukaericba@gmail.com" and f["reason"] == "prep:seat_limit_assumed"
              for f in seats_stage["flags"]), True)


def test_seats_no_campaigns_means_no_stats_call_and_stats_unavailable_flag():
    fake = _FakeHeyReach(campaign_ids=())
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_seats(provider=fake, directory=tmp)
        _record_stops(report)
    rows = {r["email"]: r for r in report["report"]["seats"]}
    row = rows["lukaericba@gmail.com"]
    check("sends_today is None when there are no campaigns to scope stats to",
          row["sends_today"], None)
    seats_stage = next(s for s in report["stages"] if s["name"] == "seats")
    check("the row is flagged prep:seat_stats_unavailable",
          any(f["id"] == "lukaericba@gmail.com" and f["reason"] == "prep:seat_stats_unavailable"
              for f in seats_stage["flags"]), True)
    stats_calls = [c for c in fake.calls if c[0] == "_request" and c[2] == "/stats/GetOverallStats"]
    check("no /stats/GetOverallStats call was made", stats_calls, [])


def test_seats_only_touches_the_three_allowed_reads():
    fake = _FakeHeyReach()
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_seats(provider=fake, directory=tmp)
        _record_stops(report)
    check("cmd_seats exits 0", code, 0)
    check("accounts() was called", ("accounts",) in fake.calls, True)
    check("campaigns() was called", ("campaigns",) in fake.calls, True)
    for call in fake.calls:
        if call[0] == "_request":
            check("every _request call is POST /stats/GetOverallStats",
                  (call[1], call[2]), ("POST", "/stats/GetOverallStats"))
        else:
            check("every non-_request call is accounts or campaigns",
                  call[0] in ("accounts", "campaigns"), True)


def test_seats_has_no_apply_flag():
    # Same structural check as test_report_has_no_apply_flag, extended to
    # the sibling "seats" command: a one-line registration, no --apply ever
    # added to it.
    with open(fleet.__file__) as f:
        lines = f.read().splitlines()
    idx = next(i for i, l in enumerate(lines) if 'sub.add_parser("seats")' in l)
    check('the seats subparser is a one-line registration (no --apply added)',
          lines[idx].strip(), 'sub.add_parser("seats")')


def test_seats_report_persisted_and_balanced():
    fake = _FakeHeyReach()
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_seats(provider=fake, directory=tmp)
        _record_stops(report)
        files = os.listdir(tmp)
    check("exactly one report file written", len(files), 1)
    check("report says balanced", report["balanced"], True)


# ---------------------------------------------------------------- 1-2. read_credentials

def test_credentials_header_must_be_exact():
    rows, problems = read_credentials(fpath("wp13-credentials-missing-header.csv"))
    check("missing imap_password named in header_problems", "imap_password" in problems, True)
    check("zero rows on a bad header", rows, [])


def test_missing_credentials_on_blank_secret_and_blank_email():
    rows, problems = read_credentials(fpath("wp13-credentials-sample.csv"))
    check("good header, no problems", problems, [])
    row4, row5 = rows[3], rows[4]
    check("row 4 is the broken (blank smtp_password) row",
          row4["email"], "broken@nairon-pm.com")
    check("row 4's problem names smtp_password", row_problem(row4), "smtp_password")
    check("row 5 is the blank-email row", row5["email"], "")
    check("row 5's problem names email", row_problem(row5), "email")


# ---------------------------------------------------------------- 3. already connected

def test_already_connected_is_skipped_not_reconnected():
    accounts_raw = fx("wp13-accounts.json")
    recorder = _Recorder(accounts_raw, fail_emails=("boom@nairon-pm.com",))
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        code1, report1 = cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=True,
                                     provider=provider, directory=tmp)
        _record_stops(report1)
        pool_ok_calls = [c for c in recorder.calls
                        if c[0] == "POST" and c[2] and c[2].get("from_email") == "pool-ok@nairon-pm.com"]
        check("save_smtp_account never called for the already-connected row",
              pool_ok_calls, [])
        check("run 1 exits 0", code1, 0)

        fleet_before = json.dumps(sorted(recorder.accounts_raw, key=lambda a: a["id"]), sort_keys=True)
        code2, report2 = cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=True,
                                     provider=provider, directory=tmp, label="fleet-connect-2")
        fleet_after = json.dumps(sorted(recorder.accounts_raw, key=lambda a: a["id"]), sort_keys=True)
        check("run 2 exits 0", code2, 0)
        check("a second full run changes nothing about the fleet (idempotent)",
              fleet_after, fleet_before)


# ---------------------------------------------------------------- 4-5. failure + verbatim

def test_connect_continues_past_a_row_failure():
    accounts_raw = fx("wp13-accounts.json")
    fail_msg = "smartlead refused mailbox boom@nairon-pm.com: sending domain not verified"
    recorder = _Recorder(accounts_raw, fail_emails=("boom@nairon-pm.com",), fail_message=fail_msg)
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=True,
                                   provider=provider, directory=tmp)
        _record_stops(report)
    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("connect run exits 0 (balanced ledger)", code, 0)
    check("row 6 (boom) failed", by_email["boom@nairon-pm.com"]["result"], "failed")
    check("row 7 (after-boom) still connected",
          by_email["after-boom@nairon-pm.com"]["result"], "connected")
    check("connect stage balanced", report["balanced"], True)


def test_vendor_message_is_verbatim():
    accounts_raw = fx("wp13-accounts.json")
    fail_msg = "smartlead 422: unprocessable — the sending domain has an SPF record but no DKIM key"
    recorder = _Recorder(accounts_raw, fail_emails=("boom@nairon-pm.com",), fail_message=fail_msg)
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=True,
                                provider=provider, directory=tmp)
        _record_stops(report)
    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("vendor message reproduced exactly, unparaphrased",
          by_email["boom@nairon-pm.com"]["vendor_message"], fail_msg)


# ---------------------------------------------------------------- 6. no secret leak

def test_no_secret_reaches_the_report_or_stdout():
    accounts_raw = fx("wp13-accounts.json")
    recorder = _Recorder(accounts_raw, fail_emails=("boom@nairon-pm.com",))
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp, _captured() as (out, err):
        _, report = cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=True,
                                provider=provider, directory=tmp)
        _record_stops(report)
    stdout_text, stderr_text = out.getvalue(), err.getvalue()
    dumped = json.dumps(report)
    check("password never on stdout", PASSWORD_VALUE in stdout_text, False)
    check("password never on stderr", PASSWORD_VALUE in stderr_text, False)
    check("password never in the persisted report", PASSWORD_VALUE in dumped, False)


# ---------------------------------------------------------------- 7. daily_limit passthrough

def test_daily_limit_passed_through_only_when_present():
    rows, problems = read_credentials(fpath("wp13-credentials-sample.csv"))
    check("no header problems", problems, [])
    row1, row2 = rows[0], rows[1]
    check("row 1 is new1 with daily_limit 12", (row1["email"], row1["daily_limit"]),
          ("new1@nairon-pm.com", "12"))
    check("row 2 is new2 with a blank daily_limit", (row2["email"], row2["daily_limit"]),
          ("new2@nairon-pm.com", ""))
    body1 = credentials_body(row1)
    body2 = credentials_body(row2)
    check("row 1's body carries max_email_per_day: 12", body1.get("max_email_per_day"), 12)
    check("row 2's body has no max_email_per_day key", "max_email_per_day" in body2, False)


# ---------------------------------------------------------------- 7b. credentials_body's Smartlead field names

def test_credentials_body_uses_smartleads_documented_field_names():
    # Verified 2026-09-17 against api.smartlead.ai/api-reference/
    # email-accounts/add-smtp, api.smartlead.ai/quickstart and the OpenAPI
    # mirror: `from_name` (one string, required), `user_name`/`password`
    # (one pair for both SMTP and IMAP), never `first_name`/`last_name`/
    # `smtp_user`/`smtp_password`/`imap_user`/`imap_password` on the wire.
    row = {
        "email": "new1@nairon-pm.com", "first_name": "New", "last_name": "One",
        "smtp_host": "smtp.nairon-pm.com", "smtp_port": "587",
        "smtp_user": "new1@nairon-pm.com", "smtp_password": "REDACTED-FIXTURE",
        "imap_host": "imap.nairon-pm.com", "imap_port": "993",
        "imap_user": "new1@nairon-pm.com", "imap_password": "REDACTED-FIXTURE",
    }
    body = credentials_body(row)
    check("from_name combines first+last", body["from_name"], "New One")
    check("from_email carries the row's email", body["from_email"], "new1@nairon-pm.com")
    check("user_name carries the SMTP username", body["user_name"], "new1@nairon-pm.com")
    check("password carries the SMTP password", body["password"], "REDACTED-FIXTURE")
    check("type is derived as SMTP for a non-Gmail/365 host", body["type"], "SMTP")
    check("no first_name key on the wire", "first_name" in body, False)
    check("no last_name key on the wire", "last_name" in body, False)
    check("no smtp_user key on the wire", "smtp_user" in body, False)
    check("no smtp_password key on the wire", "smtp_password" in body, False)
    check("no imap_user key on the wire", "imap_user" in body, False)
    check("no imap_password key on the wire", "imap_password" in body, False)
    check("imap_host still rides through under its own name",
          body["imap_host"], "imap.nairon-pm.com")
    check("imap_port still rides through, cast to int", body["imap_port"], 993)
    # Fixed 2026-09-18 — see test_connect_sends_warmup_fields_on_every_create
    # for the live-failure regression this is unit-testing at the pure-
    # function level: the 2026-09-17 pilot 400'd every mailbox on
    # `"warmup_enabled" is required` because these fields were absent.
    check("warmup_enabled defaults to True", body["warmup_enabled"], True)
    check("total_warmup_per_day defaults to 20", body["total_warmup_per_day"], 20)
    check("daily_rampup defaults to 5", body["daily_rampup"], 5)
    check("daily_rampup is an int, not a bool", isinstance(body["daily_rampup"], bool), False)
    check("reply_rate_percentage defaults to 30", body["reply_rate_percentage"], 30)


# ---------------------------------------------------------------- 7c. type derivation + warm-up on save

def test_smtp_type_derives_from_host():
    # Verified 2026-09-18 against api.smartlead.ai/api-reference/
    # email-accounts/add-smtp's "Configuration Examples": Gmail
    # Configuration (smtp.gmail.com -> "GMAIL"), Outlook/Office 365
    # Configuration (smtp.office365.com -> "OUTLOOK"), Custom SMTP
    # Configuration (any other host -> "SMTP") — also the field's own
    # documented valid-values list: GMAIL, OUTLOOK, SMTP.
    check("Google Workspace host -> GMAIL", smtp_type("smtp.gmail.com"), "GMAIL")
    check("Microsoft 365 host -> OUTLOOK", smtp_type("smtp.office365.com"), "OUTLOOK")
    check("any other host -> SMTP", smtp_type("smtp.nairon-pm.com"), "SMTP")
    check("case/whitespace-insensitive on the host",
          smtp_type("  SMTP.GMAIL.COM  "), "GMAIL")
    check("blank host -> SMTP (fails closed to the generic type)", smtp_type(""), "SMTP")


def test_credentials_body_warmup_override_and_no_warmup():
    row = {
        "email": "a@nairon-pm.com", "first_name": "A", "last_name": "One",
        "smtp_host": "smtp.nairon-pm.com", "smtp_port": "587",
        "smtp_user": "a@nairon-pm.com", "smtp_password": "x",
        "imap_host": "imap.nairon-pm.com", "imap_port": "993",
        "imap_user": "a@nairon-pm.com", "imap_password": "x",
    }
    explicit = credentials_body(row, warmup=dict(DEFAULT_WARMUP_CONFIG))
    check("an explicitly-passed warmup config rides through unchanged",
          explicit["daily_rampup"], 5)
    off = credentials_body(row, warmup={"warmup_enabled": False})
    check("--no-warmup's body carries warmup_enabled: False", off["warmup_enabled"], False)
    check("--no-warmup omits the other three warmup fields",
          {"total_warmup_per_day", "daily_rampup", "reply_rate_percentage"} & set(off), set())


def test_imap_mismatch_true_only_when_imap_creds_differ():
    same = {"smtp_user": "a@x.com", "smtp_password": "p1",
            "imap_user": "a@x.com", "imap_password": "p1"}
    diff_user = {**same, "imap_user": "b@x.com"}
    diff_password = {**same, "imap_password": "p2"}
    check("identical smtp/imap creds: no mismatch", imap_mismatch(same), False)
    check("differing imap_user: mismatch", imap_mismatch(diff_user), True)
    check("differing imap_password: mismatch", imap_mismatch(diff_password), True)


def test_connect_stops_a_row_whose_imap_credentials_differ():
    recorder = _Recorder([])
    provider = _provider(recorder)
    csv_text = (
        "email,first_name,last_name,smtp_host,smtp_port,smtp_user,smtp_password,"
        "imap_host,imap_port,imap_user,imap_password,daily_limit\n"
        "mismatch@nairon-pm.com,Mismatch,Row,smtp.nairon-pm.com,587,"
        "mismatch@nairon-pm.com,REDACTED-FIXTURE,imap.nairon-pm.com,993,"
        "other-mismatch@nairon-pm.com,REDACTED-FIXTURE,\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        csv_path = os.path.join(tmp, "creds.csv")
        with open(csv_path, "w") as f:
            f.write(csv_text)
        code, report = cmd_connect(csv_path, apply_=True, provider=provider, directory=tmp)
        _record_stops(report)
    check("connect run exits 0 (the stop is clean, not a crash)", code, 0)
    check("save_smtp_account is never called for the mismatched row",
          [c for c in recorder.calls if c[0] == "POST" and c[1] == "/email-accounts/save"], [])
    stops = [s for stage in report["stages"] for s in stage.get("stopped", [])]
    reasons = {s["reason"] for s in stops}
    check("the row stops fleet:imap_user_differs", "fleet:imap_user_differs" in reasons, True)


def _save_bodies(recorder: "_Recorder") -> list[dict]:
    """The `POST /email-accounts/save` calls that CREATE a mailbox — same
    filter `cmd_connect`'s own `bcc`-only calls need excluding by, since
    both hit the identical path."""
    return [c[2] for c in recorder.calls
            if c[0] == "POST" and c[1] == "/email-accounts/save" and "from_email" in (c[2] or {})]


def test_connect_sends_warmup_fields_on_every_create():
    # Regression for tools/ingest/runs/2026-09-17-pilot-connect-apply.json:
    # Smartlead 400'd 13/13 mailboxes with `"warmup_enabled" is required`
    # because `credentials_body` used to omit warmup fields from the
    # `save` body entirely. Passes an explicit `config` (isolated from the
    # real, checked-in `fleet_config.json`) for the same reason
    # `test_warm_reapplies_config_even_when_already_warm` does.
    recorder = _Recorder([])
    provider = _provider(recorder)
    config = {"warmup": dict(fleet.DEFAULT_WARMUP_CONFIG), "bcc": [REQUIRED_BCC],
              "pool": {}, "schedule": {}}
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=True,
                                   provider=provider, config=config, directory=tmp)
        _record_stops(report)
    check("connect run exits 0", code, 0)
    bodies = _save_bodies(recorder)
    check("at least one mailbox was created this run", len(bodies) > 0, True)
    for body in bodies:
        check(f"{body['from_email']} body carries warmup_enabled: True",
              body.get("warmup_enabled"), True)
        check(f"{body['from_email']} body's daily_rampup is the int 5",
              body.get("daily_rampup"), 5)
        check(f"{body['from_email']} body carries total_warmup_per_day: 20",
              body.get("total_warmup_per_day"), 20)
        check(f"{body['from_email']} body carries reply_rate_percentage: 30",
              body.get("reply_rate_percentage"), 30)


def test_connect_sends_bcc_on_the_create_call_itself():
    """Fixed 2026-09-18 (live pilot failure, tools/ingest/runs/
    2026-09-17-pilot-connect-apply-2.json). `bcc` is a documented field on
    `POST /email-accounts/save` itself (api.smartlead.ai/api-reference/
    email-accounts/add-smtp), so a NEW mailbox carries it from the very
    first write and never has to rely solely on the separate
    `set_account_bcc` call to become sendable."""
    recorder = _Recorder([])
    provider = _provider(recorder)
    config = {"warmup": dict(fleet.DEFAULT_WARMUP_CONFIG), "bcc": [REQUIRED_BCC],
              "pool": {}, "schedule": {}}
    with tempfile.TemporaryDirectory() as tmp:
        cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=True,
                   provider=provider, config=config, directory=tmp)
    bodies = _save_bodies(recorder)
    check("at least one mailbox was created this run", len(bodies) > 0, True)
    for body in bodies:
        check(f"{body['from_email']}'s create body already carries the required bcc",
              body.get("bcc"), REQUIRED_BCC)


def test_credentials_body_carries_bcc_at_save_time():
    row = {
        "email": "new1@nairon-pm.com", "first_name": "New", "last_name": "One",
        "smtp_host": "smtp.nairon-pm.com", "smtp_port": "587",
        "smtp_user": "new1@nairon-pm.com", "smtp_password": "x",
        "imap_host": "imap.nairon-pm.com", "imap_port": "993",
        "imap_user": "new1@nairon-pm.com", "imap_password": "x",
    }
    default_body = credentials_body(row)
    check("bcc defaults to REQUIRED_BCC when the caller passes none",
          default_body["bcc"], REQUIRED_BCC)
    explicit_body = credentials_body(row, bcc=["a@x.com", "b@x.com"])
    check("an explicit multi-address bcc list is comma-joined, same format set_account_bcc uses",
          explicit_body["bcc"], "a@x.com,b@x.com")


def test_connect_no_warmup_flag_sends_warmup_enabled_false_only():
    # A vendor mailbox that arrives pre-warmed by the vendor's own tool —
    # `--no-warmup` sends `warmup_enabled: False` alone, never the other
    # three fields (context/research/smartlead-mailbox-connect-2026-09-17.
    # md §4's double-warmup warning).
    recorder = _Recorder([])
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=True,
                                   provider=provider, directory=tmp, no_warmup=True)
        _record_stops(report)
    check("connect run exits 0", code, 0)
    bodies = _save_bodies(recorder)
    check("at least one mailbox was created this run", len(bodies) > 0, True)
    for body in bodies:
        check(f"{body['from_email']} body's warmup_enabled is False",
              body.get("warmup_enabled"), False)
        check(f"{body['from_email']} body has no total_warmup_per_day key",
              "total_warmup_per_day" in body, False)
        check(f"{body['from_email']} body has no daily_rampup key",
              "daily_rampup" in body, False)
        check(f"{body['from_email']} body has no reply_rate_percentage key",
              "reply_rate_percentage" in body, False)


def test_safe_row_redacts_credentials_body_output():
    row = {
        "email": "new1@nairon-pm.com", "first_name": "New", "last_name": "One",
        "smtp_host": "smtp.nairon-pm.com", "smtp_port": "587",
        "smtp_user": "new1@nairon-pm.com", "smtp_password": PASSWORD_VALUE,
        "imap_host": "imap.nairon-pm.com", "imap_port": "993",
        "imap_user": "new1@nairon-pm.com", "imap_password": PASSWORD_VALUE,
    }
    safe_body = safe_row(credentials_body(row))
    check("credentials_body's password key is redacted", safe_body["password"], "***")
    check("the real password never survives in the safe body",
          PASSWORD_VALUE in json.dumps(safe_body), False)
    safe_raw = safe_row(row)
    check("a raw CSV row's smtp_password is still redacted", safe_raw["smtp_password"], "***")
    check("a raw CSV row's imap_password is still redacted", safe_raw["imap_password"], "***")


# ---------------------------------------------------------------- 8. bcc on every connect

def test_bcc_set_on_every_connected_account():
    accounts_raw = fx("wp13-accounts.json")
    recorder = _Recorder(accounts_raw, fail_emails=("boom@nairon-pm.com",),
                         bcc_fail_emails=("new2@nairon-pm.com",))
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=True,
                                provider=provider, directory=tmp)
        _record_stops(report)

    bcc_calls = _bcc_calls(recorder.calls)
    connected_rows = [r for r in report["report"]["accounts"] if r["result"] == "connected"]
    check("one set_account_bcc call per connected row",
          len(bcc_calls), len(connected_rows))
    check("every bcc call asked for the required address",
          all(body["bcc"] == REQUIRED_BCC for _id, body in bcc_calls), True)

    connect_stage = next(s for s in report["stages"] if s["name"] == "connect")
    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("new2 still PASSES connect despite the bcc write failing",
          by_email["new2@nairon-pm.com"]["result"], "connected")
    check("new2's failed bcc write is flagged, not stopped",
          any(f["id"] == "new2@nairon-pm.com" and f["reason"] == "fleet:bcc_not_set"
              for f in connect_stage["flags"]), True)
    check("new2's bcc_set reads False in the report",
          by_email["new2@nairon-pm.com"]["bcc_set"], False)


# ---------------------------------------------------------------- 8b. unsafe bcc route on connect

def test_connect_detects_unsafe_bcc_write_and_stops_writing_it():
    """`cmd_connect`'s half of the same review finding as `cmd_bcc`'s
    corruption test: a mailbox this run JUST created, whose immediate
    bcc-set write blanks its own freshly-written credentials, must be
    caught (never reported plain 'connected'), and no later row in the same
    CSV should get the same treatment attempted on it."""
    accounts_raw = fx("wp13-accounts.json")
    recorder = _Recorder(accounts_raw, bcc_overwrite_emails=("new1@nairon-pm.com",))
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=True,
                                provider=provider, directory=tmp)
        _record_stops(report)

    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("new1 is reported unsafe, never plain 'connected'",
          by_email["new1@nairon-pm.com"]["result"], "connected_unsafe")
    check("new1's bcc_set reads False", by_email["new1@nairon-pm.com"]["bcc_set"], False)
    check("new2 (a later row) still connects — account creation is unaffected",
          by_email["new2@nairon-pm.com"]["result"], "connected")
    check("new2's bcc write is skipped, not attempted, once the route proved unsafe",
          by_email["new2@nairon-pm.com"]["bcc_set"], False)

    connect_stage = next(s for s in report["stages"] if s["name"] == "connect")
    stopped = {s["id"]: s["reason"] for s in connect_stage["stopped"]}
    check("new1 stops fleet:bcc_write_unsafe",
          stopped.get("new1@nairon-pm.com"), "fleet:bcc_write_unsafe")

    bcc_calls = _bcc_calls(recorder.calls)
    check("exactly one bcc write is attempted across the whole run",
          len(bcc_calls), 1)


# ---------------------------------------------------------------- 9. dry run

def test_dry_run_issues_zero_writes():
    accounts_raw = fx("wp13-accounts.json")
    recorder = _Recorder(accounts_raw)
    provider = _provider(recorder, dry_run=True)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_connect(fpath("wp13-credentials-sample.csv"), apply_=False,
                                   provider=provider, directory=tmp)
    posts = [c for c in recorder.calls if c[0] == "POST"]
    check("dry run issues zero POSTs", posts, [])
    check("report says applied: false", report["applied"], False)
    check("dry run still exits 0", code, 0)


# ---------------------------------------------------------------- 9b. duplicate email in the CSV

def test_duplicate_email_stops_cleanly_instead_of_crashing():
    """Regression: a second row for an email already arrived this run used
    to hit `Stage.arrive`'s "row arrived twice" `LedgerError`, uncaught, and
    take down the whole run before any report was written."""
    accounts_raw = fx("wp13-accounts.json")
    recorder = _Recorder(accounts_raw)
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_connect(fpath("wp13-credentials-duplicate.csv"), apply_=True,
                                   provider=provider, directory=tmp)
        _record_stops(report)
    check("a duplicated row no longer raises - a report comes back", bool(report), True)
    check("connect run with a duplicate row still exits 0 (balanced ledger)", code, 0)
    check("credentials stage balanced despite the duplicate", report["balanced"], True)

    cred_stage = next(s for s in report["stages"] if s["name"] == "credentials")
    check("exactly one fleet:duplicate_email stop",
          [s["reason"] for s in cred_stage["stopped"]].count("fleet:duplicate_email"), 1)

    save_calls = [c for c in recorder.calls if c[0] == "POST" and c[2]
                 and c[2].get("from_email") == "new1@nairon-pm.com"]
    check("the duplicate row never triggers a second save_smtp_account call",
          len(save_calls), 1)

    by_email = [r for r in report["report"]["accounts"] if r["email"] == "new1@nairon-pm.com"]
    check("first new1 row connects, second is reported as a duplicate",
          sorted(r["result"] for r in by_email), ["connected", "duplicate"])


# ---------------------------------------------------------------- 10-12. warm

def test_warm_reapplies_config_even_when_already_warm():
    """Regression: `acct.warmed` means "warmup is switched on at all"
    (Smartlead's `warmup_status in ('ACTIVE', ...)`), never "is configured
    the way `fleet_config.json` says". Skipping every already-on mailbox on
    that signal used to mean design §4.2's actual warmup settings were
    POSTed to zero mailboxes on any fleet Smartlead already had warming —
    which, per the package's own fixtures, was every one of them. `cmd_warm`
    must now call `set_warmup` on every healthy mailbox regardless of
    `acct.warmed`, carrying the configured values, and still flag (not
    skip) the ones that walked in already on.

    Passes an explicit `config` (built from `DEFAULT_WARMUP_CONFIG`, not
    `load_config()`'s real read of the repo) so this test's expectation
    never depends on whatever the checked-in `tools/ingest/fleet_config.
    json` happens to say — that file is Jay/Luka's own tuning surface, not
    a test fixture, and should stay free to diverge from the code default
    without silently breaking this assertion."""
    accounts_raw = fx("wp13-warm-accounts.json")
    recorder = _Recorder(accounts_raw)
    provider = _provider(recorder)
    config = {"warmup": dict(fleet.DEFAULT_WARMUP_CONFIG), "bcc": [REQUIRED_BCC],
              "pool": {}, "schedule": {}}
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_warm(apply_=True, provider=provider, config=config, directory=tmp)
        _record_stops(report)
    warm_calls = [c for c in recorder.calls if c[0] == "POST" and c[1].endswith("/203/warmup")]
    check("already-warm account still gets ONE set_warmup call", len(warm_calls), 1)
    check("that call carries the configured warmup settings",
          warm_calls[0][2], dict(fleet.DEFAULT_WARMUP_CONFIG))
    warm_stage = next(s for s in report["stages"] if s["name"] == "warm")
    check("already-warm flagged fleet:already_warm (informational, not a skip)",
          any(f["id"] == "already-warm@nairon-pm.com" and f["reason"] == "fleet:already_warm"
              for f in warm_stage["flags"]), True)
    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("already-warm's result reads 'reconfigured', not 'already_warm'",
          by_email["already-warm@nairon-pm.com"]["result"], "reconfigured")
    check("a mailbox warming for the first time still reads 'warming'",
          by_email["warm-ready@nairon-pm.com"]["result"], "warming")


def test_warm_stops_a_suspended_mailbox_with_warmup_not_ready():
    accounts_raw = fx("wp13-warm-accounts.json")
    recorder = _Recorder(accounts_raw)
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_warm(apply_=True, provider=provider, directory=tmp)
        _record_stops(report)
    warm_stage = next(s for s in report["stages"] if s["name"] == "warm")
    stopped = {s["id"]: s["reason"] for s in warm_stage["stopped"]}
    check("suspended mailbox stops fleet:warmup_not_ready",
          stopped.get("suspended-warm@nairon-pm.com"), "fleet:warmup_not_ready")
    warm_calls = [c for c in recorder.calls if c[0] == "POST" and c[1].endswith("/204/warmup")]
    check("a not-ready mailbox never gets a set_warmup call", warm_calls, [])


def test_warm_failure_is_verbatim_and_continues():
    accounts_raw = fx("wp13-warm-accounts.json")
    recorder = _Recorder(accounts_raw, warmup_fail_ids=(202,))
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_warm(apply_=True, provider=provider, directory=tmp)
        _record_stops(report)
    warm_stage = next(s for s in report["stages"] if s["name"] == "warm")
    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("warm-fail's vendor message is verbatim",
          by_email["warm-fail@nairon-pm.com"]["vendor_message"],
          "smartlead warmup refused: mailbox not yet DNS-verified")
    check("warm-ready still warms despite warm-fail's failure",
          by_email["warm-ready@nairon-pm.com"]["result"], "warming")
    check("warm stage balanced", report["balanced"], True)


# ---------------------------------------------------------------- 12b. bcc backfill

def test_bcc_backfill_writes_missing_and_flags_already_set():
    """Regression: `connect` only ever writes the BCC on a mailbox it just
    created — an OAuth mailbox or an already-connected SMTP one never goes
    through that path, and `pool:no_bcc` holds it out of the shared pool
    forever unless something else backfills it. `cmd_bcc` is that
    something else."""
    accounts_raw = fx("wp13-accounts.json")
    # id 106 (nobcc@nairon-pm.com) already carries no bcc in the shared
    # fixture — reused here, plus one extra row (own copy, not edited in
    # the shared fixture) to exercise the failure path too.
    fail_row = dict(accounts_raw[5])
    check("fixture sanity: row 5 really is the no-bcc row", fail_row["from_email"], "nobcc@nairon-pm.com")
    fail_row = {**fail_row, "id": 999, "from_email": "bcc-fail@nairon-pm.com"}
    accounts_raw = accounts_raw + [fail_row]
    recorder = _Recorder(accounts_raw, bcc_fail_emails=("bcc-fail@nairon-pm.com",))
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_bcc(apply_=True, provider=provider, directory=tmp)
        _record_stops(report)

    bcc_calls = _bcc_calls(recorder.calls)
    called_ids = sorted(acct_id for acct_id, _body in bcc_calls)
    check("a write is attempted only for the two accounts missing the bcc",
          called_ids, [106, 999])

    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("nobcc gets the bcc written", by_email["nobcc@nairon-pm.com"]["result"], "set")
    check("bcc-fail's vendor message is verbatim",
          by_email["bcc-fail@nairon-pm.com"]["vendor_message"],
          "smartlead: bcc write refused for bcc-fail@nairon-pm.com, mailbox locked")
    check("an account that already carries the bcc is never re-written",
          by_email["pool-ok@nairon-pm.com"]["result"], "already_set")

    bcc_stage = next(s for s in report["stages"] if s["name"] == "bcc")
    check("the already-set account is flagged fleet:bcc_already_set",
          any(f["id"] == "pool-ok@nairon-pm.com" and f["reason"] == "fleet:bcc_already_set"
              for f in bcc_stage["flags"]), True)
    check("bcc-fail stops fleet:bcc_failed",
          next(s["reason"] for s in bcc_stage["stopped"] if s["id"] == "bcc-fail@nairon-pm.com"),
          "fleet:bcc_failed")
    check("bcc stage balances (one real stop, everything else accounted for)",
          report["balanced"], True)
    check("cmd_bcc still exits 0 (a stopped row doesn't unbalance the ledger)", code, 0)


# ---------------------------------------------------------------- 12c. unsafe bcc route

def test_bcc_write_detects_full_overwrite_and_stops_before_corrupting_the_rest():
    """Regression for the review finding that `set_account_bcc`'s
    `{"id", "bcc"}` body goes through the SAME `/email-accounts/save` route
    `save_smtp_account` uses to CREATE a mailbox with a full body, and
    whether a partial body there merges or upserts the whole object is
    UNVERIFIED against the live API. The old `_Recorder` hard-coded the
    merge assumption, so nothing in this suite could ever have caught a
    full-object-upsert bug; `bcc_overwrite_emails` now simulates exactly
    that, and `cmd_bcc` must (a) detect it independently of
    `set_account_bcc`'s own bcc-only read-back, (b) stop that row
    `fleet:bcc_write_unsafe` rather than report `set`, and (c) refuse every
    remaining row this run rather than risk corrupting it identically."""
    accounts_raw = fx("wp13-accounts.json")
    # A second missing-bcc row, sorting AFTER nobcc@ so it is the one that
    # proves the circuit breaker refuses a LATER, otherwise-writable row —
    # every other account in the shared fixture already carries the bcc.
    second_missing = {**dict(accounts_raw[5]), "id": 999, "from_email": "zzz-no-bcc@nairon-pm.com"}
    check("fixture sanity: the row copied for the second gap really lacked bcc",
          second_missing["bcc"], "")
    accounts_raw = accounts_raw + [second_missing]
    recorder = _Recorder(accounts_raw, bcc_overwrite_emails=("nobcc@nairon-pm.com",))
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_bcc(apply_=True, provider=provider, directory=tmp)
        _record_stops(report)

    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("the corrupted row is reported unsafe, never 'set'",
          by_email["nobcc@nairon-pm.com"]["result"], "unsafe")
    check("its vendor_message names the blanked fields",
          "first_name" in by_email["nobcc@nairon-pm.com"]["vendor_message"], True)
    check("a later, otherwise-writable row is refused, not written",
          by_email["zzz-no-bcc@nairon-pm.com"]["result"], "skipped_unsafe")

    bcc_stage = next(s for s in report["stages"] if s["name"] == "bcc")
    stopped = {s["id"]: s["reason"] for s in bcc_stage["stopped"]}
    check("nobcc stops fleet:bcc_write_unsafe",
          stopped.get("nobcc@nairon-pm.com"), "fleet:bcc_write_unsafe")
    check("the later row stops fleet:bcc_skipped_unsafe_route",
          stopped.get("zzz-no-bcc@nairon-pm.com"), "fleet:bcc_skipped_unsafe_route")

    write_attempts = _bcc_calls(recorder.calls)
    check("exactly one bcc write is attempted — the one that revealed the bug",
          [acct_id for acct_id, _body in write_attempts], [106])
    check("bcc stage balances (every row lands passed or stopped somewhere)",
          report["balanced"], True)
    check("cmd_bcc still exits 0 (stops don't unbalance the ledger)", code, 0)


def test_load_config_passes_pool_and_schedule_through_verbatim():
    """Regression: `load_config` used to return only {"warmup", "bcc"},
    silently discarding `fleet_config.json`'s `pool` and `schedule` blocks
    no matter what was tuned in the file."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "fleet_config.json")
        with open(path, "w") as f:
            json.dump({
                "warmup": {"total_warmup_per_day": 40},
                "bcc": ["crm@naironai.com"],
                "pool": {"min_days_in_warmup": 21, "min_reputation_percent": 95},
                "schedule": {"base_start": "10:00", "slots": 12, "offset_minutes": 10},
            }, f)
        config = load_config(path)
    check("pool block passed through verbatim", config["pool"],
          {"min_days_in_warmup": 21, "min_reputation_percent": 95})
    check("schedule block passed through verbatim", config["schedule"],
          {"base_start": "10:00", "slots": 12, "offset_minutes": 10})
    check("warmup override still applied on top of the defaults",
          config["warmup"]["total_warmup_per_day"], 40)


def test_load_config_defaults_pool_and_schedule_to_empty_dicts():
    with tempfile.TemporaryDirectory() as tmp:
        config = load_config(os.path.join(tmp, "no-such-file.json"))
    check("no file on disk: pool defaults to {}", config["pool"], {})
    check("no file on disk: schedule defaults to {}", config["schedule"], {})


# ---------------------------------------------------------------- 13-15. smartlead_pool

def test_smartlead_pool_one_row_per_exclusion_reason():
    accounts_raw = fx("wp13-accounts.json")
    warmup = fx("wp13-warmup-stats.json")
    accounts = _accounts_from_raw(accounts_raw, warmup)
    pool, exclusions = smartlead_pool(accounts, warmup)
    check("exactly one email admitted", pool, ["pool-ok@nairon-pm.com"])
    by_email = {e["email"]: e["reason"] for e in exclusions}
    check("102 suspended -> connection_error",
          by_email["suspended@nairon-pm.com"], "pool:connection_error")
    check("103 too young -> warmup_incomplete",
          by_email["young@nairon-pm.com"], "pool:warmup_incomplete")
    check("104 bad reputation -> warmup_incomplete",
          by_email["badrep@nairon-pm.com"], "pool:warmup_incomplete")
    check("105 no name -> no_sender_name",
          by_email["noname@nairon-pm.com"], "pool:no_sender_name")
    check("106 no bcc -> no_bcc",
          by_email["nobcc@nairon-pm.com"], "pool:no_bcc")
    check("107 suspended AND no name -> connection_error wins (precedence)",
          by_email["suspended-noname@nairon-pm.com"], "pool:connection_error")
    check("108 errored warmup stats -> warmup_incomplete",
          by_email["statserror@nairon-pm.com"], "pool:warmup_incomplete")
    check("109 no signature -> no_signature",
          by_email["nosig@nairon-pm.com"], "pool:no_signature")
    check("every non-admitted email got exactly one exclusion",
          len(exclusions), len(accounts_raw) - 1)


def test_reputation_ok_percent_word_and_unparseable():
    good = ("good", "excellent")
    check('"95%" is ok', reputation_ok("95%", good=good, min_percent=90.0), True)
    check("95 (number) is ok", reputation_ok(95, good=good, min_percent=90.0), True)
    check('"good" (word) is ok', reputation_ok("good", good=good, min_percent=90.0), True)
    check('"40%" is not ok', reputation_ok("40%", good=good, min_percent=90.0), False)
    check("None is not ok (fails closed)", reputation_ok(None, good=good, min_percent=90.0), False)
    check('"" is not ok (fails closed)', reputation_ok("", good=good, min_percent=90.0), False)
    check('"banana" is not ok (fails closed)',
          reputation_ok("banana", good=good, min_percent=90.0), False)


def test_missing_or_errored_warmup_stats_never_admits_to_pool():
    warmup = fx("wp13-warmup-stats.json")
    stats_108 = warmup["statserror@nairon-pm.com"]
    check("account 108's stats carry an error key", "error" in stats_108, True)
    ready, detail = warmup_ready(stats_108, min_days=14, good=("good", "excellent"), min_percent=90.0)
    check("errored warmup stats are never ready", ready, False)
    check("the error detail names the failure", "error" in detail.lower() or "500" in detail, True)
    check("None stats are never ready",
          warmup_ready(None, min_days=14, good=("good", "excellent"), min_percent=90.0)[0], False)
    check("empty-dict stats are never ready",
          warmup_ready({}, min_days=14, good=("good", "excellent"), min_percent=90.0)[0], False)


# ---------------------------------------------------------------- platform_of / ramp_limit

def test_platform_of_derives_from_host_or_type():
    check("smtp.gmail.com -> google", platform_of({"smtp_host": "smtp.gmail.com"}), "google")
    check("SMTP.GMAIL.COM (case/space) -> google",
          platform_of({"smtp_host": " SMTP.GMAIL.COM "}), "google")
    check("smtp.office365.com -> microsoft",
          platform_of({"smtp_host": "smtp.office365.com"}), "microsoft")
    check("a custom SMTP host -> other",
          platform_of({"smtp_host": "smtp.nairon-pm.com"}), "other")
    check("no smtp_host, type GMAIL -> google (OAuth mailbox)",
          platform_of({"type": "GMAIL"}), "google")
    check("no smtp_host, type OUTLOOK -> microsoft (OAuth mailbox)",
          platform_of({"type": "OUTLOOK"}), "microsoft")
    check("neither signal present -> other", platform_of({}), "other")
    check("type lowercase still matches", platform_of({"type": "gmail"}), "google")


def test_ramp_limit_table_google():
    google_cfg = {"min_days_in_warmup": 14, "entry_limit": 5, "ramp_step": 2,
                 "ramp_every_days": 3, "target_limit": 10}
    table = [
        (14, 5), (16, 5), (17, 7), (19, 7), (20, 9), (22, 9), (23, 10), (100, 10),
    ]
    for days, want in table:
        check(f"google day {days} -> limit {want}", ramp_limit(days, google_cfg), want)


def test_ramp_limit_table_microsoft():
    microsoft_cfg = {"min_days_in_warmup": 21, "entry_limit": 2, "ramp_step": 1,
                     "ramp_every_days": 3, "target_limit": 5}
    table = [
        (21, 2), (23, 2), (24, 3), (26, 3), (27, 4), (30, 5), (100, 5),
    ]
    for days, want in table:
        check(f"microsoft day {days} -> limit {want}", ramp_limit(days, microsoft_cfg), want)


def test_ramp_limit_bare_config_falls_back_to_entry_limit():
    check("empty platform config -> 0 (every field defaults to 0)", ramp_limit(50, {}), 0)


def test_pool_admission_uses_platform_specific_threshold():
    """google admits at 14 days, microsoft needs 21 — the flat `pool.
    min_days_in_warmup` (14) would have wrongly admitted the young
    Microsoft account below if platform-specific thresholds weren't
    actually wired through `smartlead_pool`."""
    platforms = {"google": {"min_days_in_warmup": 14},
                "microsoft": {"min_days_in_warmup": 21}}
    common = {"is_suspended": False, "first_name": "A", "last_name": "B",
             "bcc": "crm@naironai.com", "signature": "sig"}
    accounts_raw = [
        {**common, "id": 1, "from_email": "g-young@nairon-pm.com", "smtp_host": "smtp.gmail.com"},
        {**common, "id": 2, "from_email": "g-ready@nairon-pm.com", "smtp_host": "smtp.gmail.com"},
        {**common, "id": 3, "from_email": "ms-young@nairon-pm.com", "smtp_host": "smtp.office365.com"},
        {**common, "id": 4, "from_email": "ms-ready@nairon-pm.com", "smtp_host": "smtp.office365.com"},
        {**common, "id": 5, "from_email": "other-young@nairon-pm.com"},
    ]
    warmup = {
        "g-young@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 10},
        "g-ready@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 20},
        # 15 days clears the flat old default (14) but not Microsoft's real
        # threshold (21) — this is the exact case a flat number gets wrong.
        "ms-young@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 15},
        "ms-ready@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 25},
        "other-young@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 10},
    }
    accounts = _accounts_from_raw(accounts_raw, warmup)
    pool, exclusions = smartlead_pool(accounts, warmup, platforms=platforms)
    check("both -ready accounts admitted", pool,
          ["g-ready@nairon-pm.com", "ms-ready@nairon-pm.com"])
    by_email = {e["email"]: e for e in exclusions}
    check("google-young excluded, warmup_incomplete",
          by_email["g-young@nairon-pm.com"]["reason"], "pool:warmup_incomplete")
    check("google-young detail names the platform and its threshold",
          "'google'" in by_email["g-young@nairon-pm.com"]["detail"] and
          "14" in by_email["g-young@nairon-pm.com"]["detail"], True)
    check("microsoft-young (15d) excluded even though 15 >= the old flat 14",
          by_email["ms-young@nairon-pm.com"]["reason"], "pool:warmup_incomplete")
    check("microsoft-young detail names the platform and its threshold",
          "'microsoft'" in by_email["ms-young@nairon-pm.com"]["detail"] and
          "21" in by_email["ms-young@nairon-pm.com"]["detail"], True)
    check("other-platform account still uses the flat pool.min_days_in_warmup fallback (14)",
          by_email["other-young@nairon-pm.com"]["reason"], "pool:warmup_incomplete")


# ---------------------------------------------------------------- 16. oauth-status

def test_oauth_status_counts_and_lists_the_remaining():
    accounts_raw = fx("wp13-accounts.json")
    accounts = _accounts_from_raw(accounts_raw)
    provider = _FakeAccountsProvider(accounts)
    with tempfile.TemporaryDirectory() as tmp, _captured() as (out, _):
        code, report = cmd_oauth_status(path=fpath("wp13-oauth-expected.json"),
                                        provider=provider, directory=tmp)
        _record_stops(report)
    printed = out.getvalue()
    check("oauth-status exits 0", code, 0)
    check("prints the exact count line",
          "2 of 4 OAuth mailboxes remain to be clicked through in the Smartlead UI" in printed, True)
    check("both missing emails are listed", "m365a@nairon-pm.com" in printed, True)
    check("both missing emails are listed (2)", "gmail1@nairon-pm.com" in printed, True)
    check("the two already-connected emails are NOT listed as missing",
          "pool-ok@nairon-pm.com" in printed.split("Smartlead UI")[1], False)


def test_oauth_status_survives_a_duplicate_and_two_blank_rows():
    """Regression: `cmd_oauth_status` used to arrive every row under its
    bare (lowercased) email — a second row for the same address (a
    case-difference included, since this file is meant to hold up to 147
    restored M365 addresses assembled by hand or export, where duplicates
    are ordinary) reused that rid and hit `Stage.arrive`'s "row arrived
    twice" `LedgerError`, uncaught, before any report was written; two
    blank-email rows collided on the identical rid "" the same way. Every
    row now gets a positional identity, so both classes stop cleanly
    instead of crashing, and a real duplicate gets its own named reason."""
    accounts_raw = fx("wp13-accounts.json")
    accounts = _accounts_from_raw(accounts_raw)
    # "dup@nairon-pm.com" is connected so the FIRST occurrence passes and
    # only the repeat is the interesting row.
    accounts["dup@nairon-pm.com"] = to_account({"from_email": "dup@nairon-pm.com",
                                                 "is_suspended": False})
    provider = _FakeAccountsProvider(accounts)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_oauth_status(path=fpath("wp13-oauth-expected-duplicate.json"),
                                        provider=provider, directory=tmp)
        _record_stops(report)
    check("a duplicated/blank-row file no longer raises - a report comes back", bool(report), True)
    check("oauth-status with a duplicate and two blanks still exits 0", code, 0)
    check("oauth stage balances despite the duplicate and the blanks", report["balanced"], True)

    oauth_stage = next(s for s in report["stages"] if s["name"] == "oauth")
    reasons = [s["reason"] for s in oauth_stage["stopped"]]
    check("exactly one fleet:oauth_duplicate_email stop",
          reasons.count("fleet:oauth_duplicate_email"), 1)
    check("the two blank rows each stop under their OWN identity, not one shared blank rid",
          reasons.count("fleet:oauth_not_connected"), 2)
    stopped_ids = {s["id"] for s in oauth_stage["stopped"]}
    check("the two blank-row stops carry two DIFFERENT positional ids",
          sum(1 for rid in stopped_ids if rid.endswith(":<blank>")), 2)
    check("the first dup@ occurrence passed (it's connected), the repeat did not",
          oauth_stage["passed"], 1)


# ---------------------------------------------------------------- 17-18. hard rules

def test_fleet_py_never_mentions_save_oauth_account():
    with open(fleet.__file__) as f:
        src = f.read()
    check("save_oauth_account never appears in fleet.py",
          "save_oauth_account" in src, False)


def test_fleet_py_never_activates_a_campaign():
    with open(fleet.__file__) as f:
        src = f.read()
    check(".activate( never appears in fleet.py", ".activate(" in src, False)
    check("add_lead never appears in fleet.py", "add_lead" in src, False)


# ---------------------------------------------------------------- 19. report is GET-only

def test_report_command_issues_only_gets():
    accounts_raw = fx("wp13-accounts.json")
    warmup = fx("wp13-warmup-stats.json")
    recorder = _Recorder(accounts_raw, warmup=warmup)
    provider = _provider(recorder, dry_run=True)
    with tempfile.TemporaryDirectory() as tmp, _captured() as (out, _):
        code, report = cmd_report(provider=provider, directory=tmp)
        _record_stops(report)
    printed = out.getvalue()
    check("report exits 0", code, 0)
    check("every call the report command made was a GET",
          all(c[0] == "GET" for c in recorder.calls), True)
    check("at least one call happened", len(recorder.calls) > 0, True)
    check("summary line printed", "of 9 mailboxes are pool-ready" in printed, True)


def test_report_has_no_apply_flag():
    # A structural check: the "report" subparser in main() must never see
    # add_argument("--apply", ...) — read the source around its registration.
    with open(fleet.__file__) as f:
        lines = f.read().splitlines()
    idx = next(i for i, l in enumerate(lines) if 'sub.add_parser("report")' in l)
    check('the report subparser is a one-line registration (no --apply added)',
          lines[idx].strip(), 'sub.add_parser("report")')


# ---------------------------------------------------------------- 20. gitignore guard

def test_gitignore_guard_refuses_an_unignored_path():
    with tempfile.TemporaryDirectory() as tmp:
        csv_path = os.path.join(tmp, "fleet_credentials.csv")
        with open(csv_path, "w") as f:
            f.write("email\n")
        with _captured() as (_, err):
            code = fleet.main(["connect", "--csv", csv_path])
        check("an unignored --csv path returns 2", code, 2)
        check("the refusal names the reason", "not gitignored" in err.getvalue(), True)


def test_missing_csv_at_an_unignored_path_still_reaches_zero():
    """Regression for the prior gate failure: `main()` used to run the
    gitignore guard before checking the file even exists, so the DEFAULT
    csv path (which today doesn't exist - Jay hasn't delivered it - and
    isn't named in the repo .gitignore, since a file that doesn't exist has
    nothing to gitignore) refused unconditionally and `cmd_connect`'s own
    graceful "not delivered yet" branch was dead code. Existence now comes
    first: a --csv path with no file at it reaches that branch and returns
    0 regardless of whether the path is gitignored, and only a path that
    DOES exist is ever handed to the guard."""
    original_write_report = fleet.write_report
    with tempfile.TemporaryDirectory() as tmp:
        csv_path = os.path.join(tmp, "fleet_credentials.csv")  # never created

        def _redirected(**kwargs):
            kwargs["directory"] = tmp
            return original_write_report(**kwargs)

        fleet.write_report = _redirected
        try:
            with _captured() as (out, err):
                code = fleet.main(["connect", "--csv", csv_path])
        finally:
            fleet.write_report = original_write_report
    check("a missing --csv path returns 0, not a gitignore refusal", code, 0)
    check("prints the not-delivered-yet message",
          "has not delivered it yet" in out.getvalue(), True)
    check("no gitignore refusal is printed for a file that isn't there",
          "not gitignored" in err.getvalue(), False)


# ---------------------------------------------------------------- 21. report persisted

def test_run_report_persisted_and_balanced():
    accounts_raw = fx("wp13-accounts.json")
    accounts = _accounts_from_raw(accounts_raw)
    provider = _FakeAccountsProvider(accounts)
    with tempfile.TemporaryDirectory() as tmp:
        _, report = cmd_oauth_status(path=fpath("wp13-oauth-expected.json"),
                                     provider=provider, directory=tmp)
        _record_stops(report)
        files = os.listdir(tmp)
    check("exactly one report file written", len(files), 1)
    check("report says balanced", report["balanced"], True)


# ---------------------------------------------------------------- fleet limits

_LIMITS_PLATFORMS = {
    "google": {"min_days_in_warmup": 14, "entry_limit": 5, "ramp_step": 2,
              "ramp_every_days": 3, "target_limit": 10},
    "microsoft": {"min_days_in_warmup": 21, "entry_limit": 2, "ramp_step": 1,
                 "ramp_every_days": 3, "target_limit": 5},
}


def _limits_config(**overrides) -> dict:
    cfg = {"warmup": dict(DEFAULT_WARMUP_CONFIG), "bcc": [REQUIRED_BCC],
          "pool": {"min_days_in_warmup": 14}, "platforms": _LIMITS_PLATFORMS,
          "schedule": {}}
    cfg.update(overrides)
    return cfg


def _limits_accounts_raw() -> list[dict]:
    common = {"is_suspended": False, "first_name": "A", "last_name": "B",
             "bcc": "crm@naironai.com"}
    return [
        # google, 17 days in warmup -> ramp_limit(17, google_cfg) = 7,
        # current is 5 -> a real write is due.
        {**common, "id": 301, "from_email": "g-ramp@nairon-pm.com",
         "smtp_host": "smtp.gmail.com", "max_email_per_day": 5},
        # google, 17 days -> desired 7, current already 7 -> idempotent.
        {**common, "id": 302, "from_email": "g-set@nairon-pm.com",
         "smtp_host": "smtp.gmail.com", "max_email_per_day": 7},
        # microsoft, 10 days -> below its own 21-day threshold -> not_admitted.
        {**common, "id": 303, "from_email": "ms-young@nairon-pm.com",
         "smtp_host": "smtp.office365.com", "max_email_per_day": 2},
        # no smtp_host/type at all -> platform 'other', no platforms entry.
        {**common, "id": 304, "from_email": "other@nairon-pm.com",
         "max_email_per_day": 12},
        # google, 17 days -> desired 7, but the write itself fails.
        {**common, "id": 305, "from_email": "g-fail@nairon-pm.com",
         "smtp_host": "smtp.gmail.com", "max_email_per_day": 5},
    ]


def _limits_warmup() -> dict:
    return {
        "g-ramp@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 17},
        "g-set@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 17},
        "ms-young@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 10},
        "other@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 30},
        "g-fail@nairon-pm.com": {"warmup_reputation": "95%", "days_in_warmup": 17},
    }


def test_limits_dry_run_computes_desired_and_writes_nothing():
    recorder = _Recorder(_limits_accounts_raw(), warmup=_limits_warmup())
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_limits(apply_=False, config=_limits_config(),
                                  provider=provider, directory=tmp)
        _record_stops(report)
    check("dry run exits 0", code, 0)
    check("dry run issues zero writes to the update route",
          [c for c in recorder.calls if c[0] == "POST" and c[2] and "message_per_day" in c[2]],
          [])
    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("g-ramp would_set at the ramp-formula value (7)",
          (by_email["g-ramp@nairon-pm.com"]["result"], by_email["g-ramp@nairon-pm.com"]["desired_limit"]),
          ("would_set", 7))
    check("g-set is already at its desired value -> already_set, not would_set",
          by_email["g-set@nairon-pm.com"]["result"], "already_set")
    check("ms-young (too young for its platform) -> not_admitted, current limit unchanged",
          (by_email["ms-young@nairon-pm.com"]["result"], by_email["ms-young@nairon-pm.com"]["desired_limit"]),
          ("not_admitted", 2))
    check("other (no platform config) -> no_platform_config, current limit unchanged",
          (by_email["other@nairon-pm.com"]["result"], by_email["other@nairon-pm.com"]["desired_limit"]),
          ("no_platform_config", 12))


def test_limits_apply_writes_message_per_day_and_is_idempotent_on_rerun():
    recorder = _Recorder(_limits_accounts_raw(), warmup=_limits_warmup())
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_limits(apply_=True, config=_limits_config(),
                                  provider=provider, directory=tmp)
        _record_stops(report)
    check("apply exits 0", code, 0)
    limit_calls = sorted(
        (int(re.match(r"^/email-accounts/(\d+)$", c[1]).group(1)), c[2])
        for c in recorder.calls
        if c[0] == "POST" and re.match(r"^/email-accounts/(\d+)$", c[1])
        and c[2] and "message_per_day" in c[2])
    check("writes go to exactly the two accounts whose desired limit differs "
          "from current (g-ramp/301, g-fail/305) — g-set already matched, "
          "ms-young/other were never eligible",
          limit_calls, [(301, {"message_per_day": 7}), (305, {"message_per_day": 7})])
    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("g-ramp result is 'set' under --apply", by_email["g-ramp@nairon-pm.com"]["result"], "set")

    # Re-run against the SAME (now-mutated) recorder: g-ramp's account row
    # was updated by the first apply, so a second pass must see it as
    # already_set and issue no further write — idempotency, not just a
    # correct first write.
    with tempfile.TemporaryDirectory() as tmp2:
        code2, report2 = cmd_limits(apply_=True, config=_limits_config(),
                                    provider=provider, directory=tmp2)
        _record_stops(report2)
    by_email2 = {r["email"]: r for r in report2["report"]["accounts"]}
    check("second pass: g-ramp now reads already_set, not set again",
          by_email2["g-ramp@nairon-pm.com"]["result"], "already_set")
    # Only the FIRST apply's call to account 301 should exist across BOTH
    # passes — the recorder is the same mutable object both calls share.
    calls_to_301 = [c for c in recorder.calls
                    if c[0] == "POST" and c[1] == "/email-accounts/301"
                    and c[2] and "message_per_day" in c[2]]
    check("account 301 was written to exactly once across both runs (idempotent)",
          len(calls_to_301), 1)


def test_limits_write_failure_stops_limits_failed_verbatim():
    recorder = _Recorder(_limits_accounts_raw(), warmup=_limits_warmup(),
                         limits_fail_emails=("g-fail@nairon-pm.com",))
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_limits(apply_=True, config=_limits_config(),
                                  provider=provider, directory=tmp)
        _record_stops(report)
    by_email = {r["email"]: r for r in report["report"]["accounts"]}
    check("g-fail's vendor message is verbatim",
          by_email["g-fail@nairon-pm.com"]["vendor_message"],
          "smartlead: daily limit write refused for g-fail@nairon-pm.com, mailbox locked")
    limits_stage = next(s for s in report["stages"] if s["name"] == "limits")
    check("g-fail stops fleet:limits_failed",
          next(s["reason"] for s in limits_stage["stopped"] if s["id"] == "g-fail@nairon-pm.com"),
          "fleet:limits_failed")
    check("limits stage balances (one real stop, everything else accounted for)",
          report["balanced"], True)
    check("cmd_limits still exits 0 (a stopped row doesn't unbalance the ledger)", code, 0)


def test_limits_flags_already_set_and_no_platform_config():
    recorder = _Recorder(_limits_accounts_raw(), warmup=_limits_warmup())
    provider = _provider(recorder)
    with tempfile.TemporaryDirectory() as tmp:
        code, report = cmd_limits(apply_=True, config=_limits_config(),
                                  provider=provider, directory=tmp)
        _record_stops(report)
    limits_stage = next(s for s in report["stages"] if s["name"] == "limits")
    flags = {(f["id"], f["reason"]) for f in limits_stage["flags"]}
    check("g-set flagged fleet:limit_already_set",
          ("g-set@nairon-pm.com", "fleet:limit_already_set") in flags, True)
    check("other flagged fleet:no_platform_config",
          ("other@nairon-pm.com", "fleet:no_platform_config") in flags, True)
    check("cmd_limits exits 0", code, 0)


def test_limits_has_apply_flag():
    # Unlike report/oauth-status/seats, `limits` DOES write (under --apply)
    # — a structural check that its subparser really registers `--apply`.
    with open(fleet.__file__) as f:
        src = f.read()
    idx = src.index('sub.add_parser("limits")')
    snippet = src[idx:idx + 300]
    check("the limits subparser registers --apply", '"--apply"' in snippet, True)
    check("the limits subparser registers --label", '"--label"' in snippet, True)


# ---------------------------------------------------------------- 22. every code reachable

def test_every_fleet_reason_code_is_reachable():
    all_codes: set[str] = set()
    for codes in FLEET_REASONS.values():
        all_codes |= set(codes)
    missing = all_codes - _REACHED_CODES
    check(f"every FLEET_REASONS stop code was reached by some earlier test "
          f"(missing: {sorted(missing)})", missing, set())


# ---------------------------------------------------------------- run all

TESTS = (
    test_credentials_header_must_be_exact,
    test_missing_credentials_on_blank_secret_and_blank_email,
    test_already_connected_is_skipped_not_reconnected,
    test_connect_continues_past_a_row_failure,
    test_vendor_message_is_verbatim,
    test_no_secret_reaches_the_report_or_stdout,
    test_daily_limit_passed_through_only_when_present,
    test_credentials_body_uses_smartleads_documented_field_names,
    test_smtp_type_derives_from_host,
    test_credentials_body_warmup_override_and_no_warmup,
    test_imap_mismatch_true_only_when_imap_creds_differ,
    test_connect_stops_a_row_whose_imap_credentials_differ,
    test_connect_sends_warmup_fields_on_every_create,
    test_connect_sends_bcc_on_the_create_call_itself,
    test_credentials_body_carries_bcc_at_save_time,
    test_connect_no_warmup_flag_sends_warmup_enabled_false_only,
    test_safe_row_redacts_credentials_body_output,
    test_bcc_set_on_every_connected_account,
    test_connect_detects_unsafe_bcc_write_and_stops_writing_it,
    test_dry_run_issues_zero_writes,
    test_duplicate_email_stops_cleanly_instead_of_crashing,
    test_warm_reapplies_config_even_when_already_warm,
    test_warm_stops_a_suspended_mailbox_with_warmup_not_ready,
    test_warm_failure_is_verbatim_and_continues,
    test_bcc_backfill_writes_missing_and_flags_already_set,
    test_bcc_write_detects_full_overwrite_and_stops_before_corrupting_the_rest,
    test_load_config_passes_pool_and_schedule_through_verbatim,
    test_load_config_defaults_pool_and_schedule_to_empty_dicts,
    test_smartlead_pool_one_row_per_exclusion_reason,
    test_reputation_ok_percent_word_and_unparseable,
    test_missing_or_errored_warmup_stats_never_admits_to_pool,
    # platform-specific pool admission + daily-limit ramp (adopted plan)
    test_platform_of_derives_from_host_or_type,
    test_ramp_limit_table_google,
    test_ramp_limit_table_microsoft,
    test_ramp_limit_bare_config_falls_back_to_entry_limit,
    test_pool_admission_uses_platform_specific_threshold,
    test_oauth_status_counts_and_lists_the_remaining,
    test_oauth_status_survives_a_duplicate_and_two_blank_rows,
    test_fleet_py_never_mentions_save_oauth_account,
    test_fleet_py_never_activates_a_campaign,
    test_report_command_issues_only_gets,
    test_report_has_no_apply_flag,
    test_gitignore_guard_refuses_an_unignored_path,
    test_missing_csv_at_an_unignored_path_still_reaches_zero,
    test_run_report_persisted_and_balanced,
    # fleet limits (adopted platform-ramp plan)
    test_limits_dry_run_computes_desired_and_writes_nothing,
    test_limits_apply_writes_message_per_day_and_is_idempotent_on_rerun,
    test_limits_write_failure_stops_limits_failed_verbatim,
    test_limits_flags_already_set_and_no_platform_config,
    test_limits_has_apply_flag,
    # WPL4 unit B: LinkedIn seat report
    test_seats_two_of_three_connected_ready,
    test_seats_one_connected_stops_missing,
    test_seats_empty_list_stops_missing_and_names_the_ui_crosscheck,
    test_seats_unreadable_accounts_carries_vendor_text_verbatim,
    test_seats_seat_at_limit_is_flagged_over_limit,
    test_seats_vendor_limit_absent_falls_back_to_ours,
    test_seats_no_campaigns_means_no_stats_call_and_stats_unavailable_flag,
    test_seats_only_touches_the_three_allowed_reads,
    test_seats_has_no_apply_flag,
    test_seats_report_persisted_and_balanced,
    # must run last — it reads what every earlier test folded into _REACHED_CODES
    test_every_fleet_reason_code_is_reachable,
)


def main(argv: list[str] | None = None) -> int:
    # Every writing test above already passes its own `directory=tmp`
    # (`tempfile.TemporaryDirectory()`), so this suite writes nothing to
    # the real `tools/ingest/runs/` today. `isolated_runs()` plus the guard
    # below are defense-in-depth against a future case that forgets to.
    _before_runs = real_runs_snapshot()
    with isolated_runs():
        for fn in TESTS:
            fn()
    _leaked = sorted(real_runs_snapshot() - _before_runs)
    if _leaked:
        FAILURES.append(
            "a test in this suite wrote to the real tools/ingest/runs/ directory: "
            f"{_leaked}")

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} fleet (WP13) tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
