"""
tools/linkedin/test_probe.py — WPU3b unit U4's own test suite, plus the
aggregator for the whole `tools/linkedin/probe/` package.

`python3 -m tools.linkedin.test_probe` runs, in order: every sibling unit's
own suite (`probe.test_allowlist`, `probe.test_http`, `probe.test_sanitise`,
`probe.test_taxonomy` — each already green on its own, re-run here so one
command proves the whole package rather than four), then this file's own
checks against `probe.contract` (`build_plan`, the CLI's response
classification, the ledger wiring, and the run report's shape) using a fake
transport and `tempfile.TemporaryDirectory` for both the fixtures directory
and the runs directory. **No network, ever** — every check here either
calls `contract.build_plan` directly (pure) or drives `contract.run()`
through a monkeypatched `probe.http.urllib_transport` that raises on any
call it was not told to expect, so a check that thinks it is offline but
accidentally issues a real request fails loudly instead of hanging on a
socket.

House style matches `test_reasons.py` / `test_taxonomy.py`: small
`check_*(passed)` functions that `assert` and append one `"PASS: ..."`
label; a raised `AssertionError` stops the whole run right there and
`main()` prints it as `FAIL: ...` and exits 1.
"""
from __future__ import annotations

import contextlib
import json
import sys
import tempfile
from pathlib import Path

from tools.linkedin.probe import allowlist as al
from tools.linkedin.probe import contract
from tools.linkedin.probe import http
from tools.linkedin.probe import reasons
from tools.linkedin.probe import test_allowlist
from tools.linkedin.probe import test_http
from tools.linkedin.probe import test_sanitise
from tools.linkedin.probe import test_taxonomy


# ---------------------------------------------------------------------------
# Fake transport — a dict of (method, path) -> http.Response, keyed exactly
# on what ProbeClient.call() builds (no query string in the key: every
# route this package issues is uniquely identified by method + path alone).
# Any call not in the map raises, which is what makes "no network, ever"
# a property this suite actually checks rather than merely asserts in prose.
# ---------------------------------------------------------------------------


class _FakeTransport:
    def __init__(self, routes: dict[tuple[str, str], http.Response]) -> None:
        self._routes = dict(routes)
        self.calls: list[tuple[str, str]] = []
        # One entry appended per call, in order, keyed the same way as
        # `calls` -- lets a test inspect exactly what BODY a write sent
        # (e.g. confirming a POST carried a provider id, never a public
        # identifier) without changing the routing key (method + path only).
        self.bodies: list[tuple[str, str, object]] = []

    def __call__(self, method: str, url: str, headers: dict, body=None) -> http.Response:
        # Strip the base URL and any query string -- the routing key is
        # method + path only.
        path = url.split("://", 1)[-1].split("/", 1)[-1]
        path = "/" + path.split("?", 1)[0]
        self.calls.append((method, path))
        self.bodies.append((method, path, body))
        key = (method, path)
        if key not in self._routes:
            raise AssertionError(f"fake transport got an unexpected call: {method} {path}")
        return self._routes[key]


def _resp(status: int, body=None, headers: dict | None = None) -> http.Response:
    return http.Response(status=status, body=body, text=json.dumps(body) if body else "",
                          headers=headers or {})


_ACCOUNT_ID = "acct_live_1"
# The v1 Account shape (reference: accountscontroller_getaccountbyid): there
# is no top-level `status`, no `is_locked`, no `metadata` and no
# `auto_proxy_country` -- status lives per source, and the LinkedIn public
# identifier lives under `connection_params.im`.
_SEAT_ACCOUNT_BODY = {
    "object": "Account", "id": _ACCOUNT_ID, "type": "LINKEDIN",
    "name": "throwaway", "created_at": "2026-09-18T05:43:16.576Z", "groups": [],
    "sources": [{"id": f"{_ACCOUNT_ID}_MESSAGING", "status": "OK"}],
    "connection_params": {"im": {"publicIdentifier": al.SEAT_PUBLIC_IDENTIFIER,
                                  "connection_method": "credentials"}},
}
_WRONG_SEAT_ACCOUNT_BODY = {
    "object": "Account", "id": "acct_wrong", "type": "LINKEDIN",
    "name": "someone else", "created_at": "2026-09-18T05:43:16.576Z", "groups": [],
    "sources": [{"id": "acct_wrong_MESSAGING", "status": "OK"}],
    "connection_params": {"im": {"publicIdentifier": "someone-else-1234567890"}},
}


def _add_profile_routes(routes: dict, account_id: str, recipients: tuple,
                        distances: dict | None = None) -> dict:
    """A caller that passes non-empty `recipients` into `_run_and_capture_ledger`
    also gets a `read:profile:i` row per recipient (build_plan sizes profile
    reads to the recipient count) -- every such test must give the fake
    transport a response for each one, or it correctly raises on the
    unexpected call rather than silently doing nothing.

    `account_id` is accepted for call-site symmetry with `_base_routes` and
    is deliberately unused: a v1 profile route is
    `GET /api/v1/users/{identifier}?account_id=…`, so the account id lives in
    the QUERY STRING, which the fake transport strips before routing.
    """
    del account_id
    for r in recipients:
        routes[("GET", f"/api/v1/users/{r.public_identifier}")] = _resp(
            200, {"object": "UserProfile", "provider_id": f"provider-{r.label}",
                  "public_identifier": r.public_identifier,
                  # Default FIRST_DEGREE: the happy path is "the recipient accepted",
                  # which is what lets the message step write at all (run 30's
                  # 422 taught the probe to check). Pass `distances` to override.
                  "network_distance": (distances or {}).get(r.public_identifier, "FIRST_DEGREE"),
                  "first_name": "Test", "last_name": "Recipient", "headline": "Testing"}
        )
    return routes


def _base_routes() -> dict[tuple[str, str], http.Response]:
    """Every route a full run touches when nothing goes wrong and RECIPIENTS
    is empty -- the shape most checks start from and override.

    Every key is a **v1** path. Note what is NOT in any of them: the account
    id. On v1 it rides as a query param (stripped by the fake transport
    before routing) or as a body field, never as a path segment -- so a
    regression back to the v2 account-in-path routes cannot quietly match
    one of these keys; it raises on an unexpected call instead.
    """
    return {
        ("GET", "/api/v1/accounts"): _resp(200, {
            "object": "AccountList", "items": [_SEAT_ACCOUNT_BODY],
            "cursor": None, "total_count": 1, "status_counts": {"OK": 1},
        }),
        ("GET", f"/api/v1/accounts/{_ACCOUNT_ID}"): _resp(200, _SEAT_ACCOUNT_BODY),
        ("GET", "/api/v1/users/relations"): _resp(
            200, {"object": "UserRelationsList", "items": [], "cursor": None}),
        ("GET", "/api/v1/users/invite/sent"): _resp(
            200, {"object": "InvitationList", "items": [], "cursor": None}),
        ("GET", "/api/v1/chats"): _resp(200, {"object": "ChatList", "items": [], "cursor": None}),
        ("GET", "/api/v1/webhooks"): _resp(
            200, {"object": "WebhookList", "items": [], "cursor": None}),
        # The two message writes never carry a target in their URL path
        # (route_start_chat/route_send_message put the recipient in the
        # BODY, not the path) -- so one static pair here covers every test
        # that names an accept-cohort recipient, whichever one it is.
        ("POST", "/api/v1/chats"): _resp(
            201, {"object": "ChatStarted", "chat_id": "chat-1", "message_id": "msg-1"}
        ),
        ("POST", "/api/v1/chats/chat-1/messages"): _resp(
            201, {"object": "MessageSent", "message_id": "msg-2"}
        ),
    }


_REAL_RUNS_DIR = contract.RUNS_DIR
_REAL_FIXTURES_DIR = contract.FIXTURES_DIR


def _real_fixture_digest() -> dict:
    """sha256 of every file under the real fixtures/unipile/real/ directory --
    compared before and after the whole suite so no check can silently
    rewrite WPU3b's pinned evidence again."""
    import hashlib
    out = {}
    real = _REAL_FIXTURES_DIR / "real"
    if real.is_dir():
        for f in sorted(real.iterdir()):
            if f.is_file():
                out[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


@contextlib.contextmanager
def _isolated_dirs():
    with tempfile.TemporaryDirectory() as runs_dir, tempfile.TemporaryDirectory() as fixtures_dir:
        original_runs, original_fixtures = contract.RUNS_DIR, contract.FIXTURES_DIR
        contract.RUNS_DIR = Path(runs_dir)
        contract.FIXTURES_DIR = Path(fixtures_dir)
        try:
            yield Path(runs_dir), Path(fixtures_dir)
        finally:
            contract.RUNS_DIR = original_runs
            contract.FIXTURES_DIR = original_fixtures


@contextlib.contextmanager
def _fake_env(recipients: tuple = (), transport_routes: dict | None = None):
    """Patches `http.urllib_transport`, `allowlist.RECIPIENTS`, and the
    `UNIPILE_API_KEY`/`UNIPILE_DSN` environment variables all at once,
    restoring every one of them on exit -- the shared-state seam every
    check in this file needs and none of them may leak across."""
    import os

    original_transport = http.urllib_transport
    original_recipients = al.RECIPIENTS
    original_env = {k: os.environ.get(k) for k in ("UNIPILE_API_KEY", "UNIPILE_DSN")}
    fake = _FakeTransport(transport_routes if transport_routes is not None else _base_routes())
    http.urllib_transport = fake
    al.RECIPIENTS = recipients
    os.environ["UNIPILE_API_KEY"] = "test-key-should-never-appear-anywhere"
    os.environ["UNIPILE_DSN"] = "https://fake-dsn.example.com:1"
    try:
        yield fake
    finally:
        http.urllib_transport = original_transport
        al.RECIPIENTS = original_recipients
        for k, v in original_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


# ---------------------------------------------------------------------------
# build_plan
# ---------------------------------------------------------------------------


def check_build_plan_shape_with_no_recipients(passed: list[str]) -> None:
    budgets = al.Budgets()
    plan = contract.build_plan(budgets, account_id=None, recipients=())
    ids = [c.id for c in plan]
    assert ids == [
        "read:accounts:1", "read:account:1",
        "read:relations:before", "read:relation_requests:before",
        "read:chats:1", "read:chat_messages:1", "read:webhooks:1",
        "write:invitation:note", "write:invitation:no_note",
        "read:relation_requests:after", "write:withdrawal:1",
        "write:message:start_chat", "write:message:send",
        "read:account:2",
    ], ids
    assert all(c.target is None for c in plan if c.id.startswith("write:")), \
        "with no recipients, every write's target must be None, never invented"
    passed.append("PASS: build_plan() with no recipients produces the full 14-row structural plan, every write target None")


def check_build_plan_reads_come_before_writes_except_the_after_read(passed: list[str]) -> None:
    budgets = al.Budgets()
    plan = contract.build_plan(budgets, account_id=None, recipients=())
    write_indices = [i for i, c in enumerate(plan) if c.stage == "writes"]
    first_write = write_indices[0]
    # everything before the first write is a read (reads-first, PRD order)
    assert all(c.stage == "reads" for c in plan[:first_write])
    passed.append("PASS: build_plan() puts every read before the first write")


def check_build_plan_sizes_profile_reads_to_recipient_count(passed: list[str]) -> None:
    budgets = al.Budgets()
    recipients = (
        al.Recipient(label="r1", public_identifier="pid-1", owner="luka", role="accept"),
        al.Recipient(label="r2", public_identifier="pid-2", owner="luka", role="accept"),
        al.Recipient(label="r3", public_identifier="pid-3", owner="luka", role="withdraw_only"),
    )
    plan = contract.build_plan(budgets, account_id=None, recipients=recipients)
    profile_calls = [c for c in plan if c.kind == "profile"]
    assert len(profile_calls) == 3, len(profile_calls)
    assert [c.target for c in profile_calls] == ["pid-1", "pid-2", "pid-3"]
    assert profile_calls[0].fixture == "profile_recipient_a.json"
    assert profile_calls[1].fixture == "profile_recipient_b.json"
    passed.append("PASS: build_plan() plans one profile read per named recipient, fixture names lettered a/b/c")


def check_build_plan_caps_profile_reads_at_the_budget_cap(passed: list[str]) -> None:
    budgets = al.Budgets(read={"profile": 2})
    recipients = tuple(
        al.Recipient(label=f"r{i}", public_identifier=f"pid-{i}", owner="luka", role="accept")
        for i in range(5)
    )
    plan = contract.build_plan(budgets, account_id=None, recipients=recipients)
    profile_calls = [c for c in plan if c.kind == "profile"]
    assert len(profile_calls) == 2, "profile row count must come from budgets.cap, not a literal 6"
    passed.append("PASS: build_plan() sizes profile reads off budgets.cap['profile'], not a hardcoded 6")


def check_build_plan_assigns_note_and_no_note_to_the_first_two_accept_recipients(passed: list[str]) -> None:
    budgets = al.Budgets()
    recipients = (
        al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept"),
        al.Recipient(label="recipient-b", public_identifier="pid-b", owner="mahan", role="accept"),
        al.Recipient(label="recipient-c", public_identifier="pid-c", owner="luka", role="withdraw_only"),
    )
    plan = contract.build_plan(budgets, account_id=None, recipients=recipients)
    note_row = next(c for c in plan if c.id == "write:invitation:note")
    no_note_row = next(c for c in plan if c.id == "write:invitation:no_note")
    assert note_row.target == "pid-a"
    assert no_note_row.target == "pid-b"
    assert note_row.target != no_note_row.target, "never two invitations to the same person"
    withdrawal_row = next(c for c in plan if c.id == "write:withdrawal:1")
    assert withdrawal_row.target == "pid-c", "withdrawal only ever targets a role='withdraw_only' recipient"
    passed.append("PASS: build_plan() sends the note to accept-cohort A, no-note to B, withdrawal only to a withdraw_only recipient")


def check_build_plan_never_targets_withdrawal_at_an_accept_cohort_recipient(passed: list[str]) -> None:
    budgets = al.Budgets()
    recipients = (
        al.Recipient(label="only-accept", public_identifier="pid-only", owner="luka", role="accept"),
    )
    plan = contract.build_plan(budgets, account_id=None, recipients=recipients)
    withdrawal_row = next(c for c in plan if c.id == "write:withdrawal:1")
    assert withdrawal_row.target is None, (
        "with no withdraw_only recipient named, withdrawal must stay targetless "
        "-- never substitute an accept-cohort recipient (that would cost a first accept)"
    )
    passed.append("PASS: build_plan() never substitutes an accept-cohort recipient for a missing withdraw_only one")


# ---------------------------------------------------------------------------
# The CLI: --plan issues zero calls
# ---------------------------------------------------------------------------


def check_plan_mode_issues_zero_calls(passed: list[str]) -> None:
    with _isolated_dirs(), _fake_env(recipients=()) as fake:
        rc = contract.run(apply=False, reads_only=False, seat=None, label="test-plan",
                           write_report_flag=False)
    assert rc == 0
    assert fake.calls == [], f"plan mode must never touch the transport, got {fake.calls}"
    passed.append("PASS: --plan (apply=False) issues ZERO calls through the transport")


def check_plan_mode_stops_every_row_dry_run(passed: list[str]) -> None:
    with _isolated_dirs(), _fake_env(recipients=()):
        ledger = _run_and_capture_ledger(apply=False, reads_only=False, seat=None)
    for stage_name in ("reads", "writes"):
        stg = ledger._stages[stage_name]
        assert stg.balance() is None  # raises on imbalance
        assert all(s.reason == "probe:dry_run" for s in stg._stopped)
    passed.append("PASS: --plan stops every reads/writes row with probe:dry_run, both stages balanced")


def check_plan_mode_persists_a_balanced_report(passed: list[str]) -> None:
    """U4 fixture row: '--plan against a fake transport -> zero calls,
    every row stopped probe:dry_run, a persisted report whose every stage
    has arrived == passed + stopped and balanced == true.'"""
    with _isolated_dirs() as (runs_dir, _fixtures_dir):
        with _fake_env(recipients=()) as fake:
            rc = contract.run(apply=False, reads_only=False, seat=None, label="test-plan-report",
                               write_report_flag=True)
        assert rc == 0
        assert fake.calls == []
        report_path = next(runs_dir.glob("*test-plan-report*.json"))
        report = json.loads(report_path.read_text())
    assert report["balanced"] is True, report.get("unbalanced")
    for stage in report["stages"]:
        assert stage["arrived"] == stage["passed"] + len(stage["stopped"]), stage
        if stage["name"] in ("reads", "writes"):
            assert all(s["reason"] == "probe:dry_run" for s in stage["stopped"]), stage
    passed.append("PASS: --plan persists a run report where every stage's arrived == passed + "
                   "stopped, top-level balanced == true, and every reads/writes row stopped probe:dry_run")


def check_apply_without_matching_seat_refuses_before_any_call(passed: list[str]) -> None:
    with _isolated_dirs(), _fake_env(recipients=()) as fake:
        rc = contract.run(apply=True, reads_only=False, seat="wrong-seat-name",
                           label="test-badseat", write_report_flag=False)
    assert rc == 2
    assert fake.calls == [], "a seat mismatch on the CLI flag must refuse before touching the network"
    passed.append("PASS: --apply with --seat not equal to allowlist.SEAT_LABEL refuses before any call")


def check_apply_without_env_secrets_refuses_before_any_call(passed: list[str]) -> None:
    import os
    with _isolated_dirs(), _fake_env(recipients=()) as fake:
        os.environ.pop("UNIPILE_API_KEY", None)
        rc = contract.run(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                           label="test-noenv", write_report_flag=False)
    assert rc == 2
    assert fake.calls == []
    passed.append("PASS: --apply with UNIPILE_API_KEY unset refuses before any call")


# ---------------------------------------------------------------------------
# The CLI: a real (faked) run
# ---------------------------------------------------------------------------


def _run_and_capture_ledger(*, apply: bool, reads_only: bool, seat, transport_routes=None,
                             recipients=()):
    """Runs `contract.run` inside isolated dirs and hands back the `Ledger`
    it built, by monkeypatching `Ledger` construction is unnecessary --
    `contract.run` already returns only an int, so this helper re-runs the
    plan-building and stage logic isn't duplicated; instead it captures the
    ledger via a thin wrapper that calls the same private pieces `run` does.
    Kept simple: re-imports `contract.run`'s own `Ledger` by patching
    `contract.Ledger` to capture the instance it builds.
    """
    # Evidence guard (2026-09-19 00:22: a check without `_isolated_dirs()` ran
    # the real contract.run and overwrote five WPU3b fixtures under
    # fixtures/unipile/real/ with fake test bodies; restored from git). No
    # check may drive the run against the real runs/ or fixtures/ dirs.
    assert contract.RUNS_DIR != _REAL_RUNS_DIR and contract.FIXTURES_DIR != _REAL_FIXTURES_DIR, (
        "_run_and_capture_ledger must be called inside _isolated_dirs(): "
        "the real runs/ and fixtures/ directories are WPU3b evidence")
    captured: dict = {}
    original_ledger_cls = contract.Ledger

    class _CapturingLedger(original_ledger_cls):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            captured["ledger"] = self

    contract.Ledger = _CapturingLedger
    try:
        with _fake_env(recipients=recipients, transport_routes=transport_routes):
            contract.run(apply=apply, reads_only=reads_only, seat=seat, label="test-capture",
                         write_report_flag=False)
    finally:
        contract.Ledger = original_ledger_cls
    return captured["ledger"]


def check_seat_mismatch_stops_every_row_in_both_stages(passed: list[str]) -> None:
    routes = dict(_base_routes())
    routes[("GET", "/api/v1/accounts")] = _resp(200, {"object": "AccountList",
                                                         "items": [_WRONG_SEAT_ACCOUNT_BODY]})
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes)
    reads_stopped = {s.id: s.reason for s in ledger._stages["reads"]._stopped}
    writes_stopped = {s.id: s.reason for s in ledger._stages["writes"]._stopped}
    assert reads_stopped["read:accounts:1"] == "probe:precondition_missing"
    # every OTHER read row never even got a chance to run
    assert all(r == "probe:precondition_missing" for rid, r in reads_stopped.items() if rid != "read:accounts:1")
    assert all(r == "probe:not_allowlisted" for r in writes_stopped.values())
    assert len(reads_stopped) == len(ledger._stages["reads"]._arrived)
    assert len(writes_stopped) == len(ledger._stages["writes"]._arrived)
    passed.append("PASS: a SeatMismatch on read:accounts:1 stops every remaining read (precondition_missing) and every write (not_allowlisted)")


def check_write_refuses_when_seat_read_never_resolved_not_just_mismatched(passed: list[str]) -> None:
    """Regression lock, review finding 2026-09-18, round one ("the seat pin
    is only enforced when the accounts read actually executes"): the old
    gate was `if seat_ok is False`, set ONLY inside the `read:accounts:1`
    branch and ONLY when that row runs its classification. If that row
    stops for any OTHER reason first (here: a network error, the sharpest
    illustration that this was never about detecting a MISMATCH), `seat_ok`
    stayed `None` forever and `client.account_id` stayed the
    construction-time placeholder `""` for the rest of the run -- so a
    write would have reached Unipile as `POST /api/v1//users/me/
    relation-requests`, never verified against the pinned seat at all.

    Round two finding ("reads run against the unverified placeholder
    account id when the seat read fails") closed the companion gap this
    check used to carve out as out-of-scope: every malformed-account-id GET
    path this plan would otherwise build against the same placeholder is
    now LEFT UNREGISTERED below, exactly like the malformed write paths
    already were -- if either gap ever reopened, this fake transport raises
    on the very first stray call, as loud a regression lock as an explicit
    assertion, and `check_reads_also_refuse_when_seat_read_never_resolved`
    below asserts the read side's stop reasons directly.
    """
    # Two accept-cohort recipients: build_plan assigns the note slot to
    # accept[0] and the no_note slot to accept[1] -- with only one named,
    # the no_note row's target would be None for an unrelated reason
    # (nobody named for that slot), which would defeat this check's point.
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    recipient_b = al.Recipient(label="recipient-b", public_identifier="pid-b", owner="mahan", role="accept")
    routes: dict = {
        ("GET", "/api/v1/accounts"): http.Response(status=0, body=None, text="", headers={}, error="dns failure"),
    }
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_a, recipient_b))
    writes_stopped = {s.id: s for s in ledger._stages["writes"]._stopped}
    for wid in ("write:invitation:note", "write:invitation:no_note",
                "write:message:start_chat", "write:message:send"):
        assert writes_stopped[wid].reason == "probe:not_allowlisted", (wid, writes_stopped[wid].reason)
        assert "seat" in writes_stopped[wid].detail.lower(), writes_stopped[wid].detail
    passed.append("PASS: when read:accounts:1 fails for a reason OTHER than a seat mismatch "
                   "(a network error), seat_ok stays None and every write still refuses -- never "
                   "sent against the unresolved placeholder account id")


def check_reads_also_refuse_when_seat_read_never_resolved(passed: list[str]) -> None:
    """Regression lock, review finding 2026-09-18, round two ("reads run
    against the unverified placeholder account id when the seat read
    fails"): `read:accounts:1` stopping for any reason OTHER than a
    confirmed mismatch (here: a network error) used to leave every OTHER
    read free to proceed against `client.account_id`'s construction-time
    placeholder `""` -- and `unipile.ts` documents that `/chats` does NOT
    validate `account_id` at all, so that read could 200 for real and get
    pinned as a fixture under nobody's account. Every malformed-account-id
    GET path this plan would build (relations, invites-sent, chats,
    webhook-conversations, both profile reads) is deliberately left
    UNREGISTERED on the fake transport: if any one of them fired, this
    check would fail loudly on the unexpected call, not silently pass.
    """
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    routes: dict = {
        ("GET", "/api/v1/accounts"): http.Response(status=0, body=None, text="", headers={}, error="dns failure"),
    }
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_a,))
    reads = ledger._stages["reads"]
    reads_stopped = {s.id: s for s in reads._stopped}
    assert reads_stopped["read:accounts:1"].reason == "probe:network_error"
    for rid in reads_stopped:
        if rid == "read:accounts:1":
            continue
        assert reads_stopped[rid].reason == "probe:precondition_missing", (rid, reads_stopped[rid].reason)
        assert "seat" in reads_stopped[rid].detail.lower(), (rid, reads_stopped[rid].detail)
    assert len(reads._passed) == 0
    assert len(reads_stopped) == len(reads._arrived)
    passed.append("PASS: when read:accounts:1 fails for a reason OTHER than a seat mismatch, "
                   "every OTHER read also refuses (precondition_missing) rather than proceeding "
                   "against the unresolved placeholder account id -- no stray call reaches the "
                   "fake transport")


def check_reads_only_with_recipients_empty_stops_every_write_not_allowlisted(passed: list[str]) -> None:
    """Allow-list enforcement (U1) runs before the reads_only gate: with
    RECIPIENTS empty (today's real state), every write's target is None
    regardless of --reads-only, so the CORRECT, more informative reason is
    probe:not_allowlisted -- never the generic probe:dry_run, and never
    probe:precondition_missing (allowlist.py's own documented contract:
    "every write this probe attempts stops with probe:not_allowlisted"
    while RECIPIENTS is unset)."""
    with _isolated_dirs():
        rc = None
        with _fake_env(recipients=()):
            rc = contract.run(apply=True, reads_only=True, seat=al.SEAT_LABEL,
                               label="test-reads-only-empty", write_report_flag=False)
        ledger = _run_and_capture_ledger(apply=True, reads_only=True, seat=al.SEAT_LABEL)
    assert rc == 0
    writes = ledger._stages["writes"]
    assert all(s.reason == "probe:not_allowlisted" for s in writes._stopped), \
        {s.id: s.reason for s in writes._stopped}
    assert "allowlist" in writes._stopped[0].detail.lower() or "RECIPIENTS" in writes._stopped[0].detail
    reads = ledger._stages["reads"]
    assert len(reads._passed) > 0, "the read half must actually execute under --reads-only"
    passed.append("PASS: --apply --reads-only with RECIPIENTS empty runs the reads and stops "
                   "every write probe:not_allowlisted (exit 0), naming the missing allow-list")


def check_reads_only_with_a_named_recipient_still_never_issues_the_write_call(passed: list[str]) -> None:
    """The reverse of the row above: once a target IS allow-listed,
    --reads-only still must not touch the network for it -- it falls
    through to the reads_only gate's own probe:dry_run, proving the
    allow-list check and the reads_only flag are two independent gates,
    neither one masking the other's job."""
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (recipient_a,))
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=True, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_a,))
    writes = ledger._stages["writes"]
    note_stop = next(s for s in writes._stopped if s.id == "write:invitation:note")
    assert note_stop.reason == "probe:dry_run", note_stop.reason
    passed.append("PASS: --apply --reads-only with a named recipient still issues ZERO write "
                   "calls (probe:dry_run), the allow-list check having already passed")


def check_reads_pass_and_pin_fixtures_when_recipients_is_empty(passed: list[str]) -> None:
    with _isolated_dirs() as (_runs, fixtures_dir):
        with _fake_env(recipients=()):
            rc = contract.run(apply=True, reads_only=True, seat=al.SEAT_LABEL,
                               label="test-reads-pin", write_report_flag=False)
        assert rc == 0
        pinned = sorted(p.name for p in fixtures_dir.glob("*.json"))
    assert "accounts_list.json" in pinned
    assert "account_get.json" in pinned
    assert "relations_page.json" in pinned
    assert "invitations_sent_page.json" in pinned
    assert "chats_list.json" in pinned
    # `GET /api/v1/webhooks` is a REAL v1 route (the v2-only
    # `/webhooks/conversations/` row it replaced could only ever 404), so this
    # row is now an ordinary passing read that pins an ordinary fixture.
    assert "webhooks_list.json" in pinned, pinned
    assert not any(name.startswith("webhook_conversations") for name in pinned), (
        "the v2-only webhook-conversations row must be gone from the plan entirely", pinned)
    passed.append("PASS: seat-independent reads pass and pin sanitised fixtures even when "
                   "RECIPIENTS is empty, the v1 webhooks list included")


def check_writes_stop_not_allowlisted_when_recipients_is_empty(passed: list[str]) -> None:
    """U1 fixture row: 'a write whose target is absent from RECIPIENTS
    (empty tuple, today's real state) -> refused with probe:not_allowlisted
    and zero transport calls issued.' Matches allowlist.py's own documented
    contract verbatim -- NOT probe:precondition_missing (a write target
    missing because nobody is allow-listed is a WHAT-may-be-called refusal,
    U1's own concern, never a generic missing-runtime-fact stop)."""
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL, recipients=())
    writes_stopped = {s.id: s for s in ledger._stages["writes"]._stopped}
    for wid in ("write:invitation:note", "write:invitation:no_note", "write:withdrawal:1",
                "write:message:start_chat", "write:message:send"):
        assert writes_stopped[wid].reason == "probe:not_allowlisted", (wid, writes_stopped[wid].reason)
    assert "RECIPIENTS is empty" in writes_stopped["write:invitation:note"].detail
    passed.append("PASS: with RECIPIENTS empty, every write (invitations, withdrawal, both "
                   "message steps) stops probe:not_allowlisted naming why, never a guessed target")


def check_no_transport_call_issued_for_a_not_allowlisted_write(passed: list[str]) -> None:
    """The second half of the same U1 fixture row: 'zero transport calls
    issued.' Every write-side route (invitations, withdrawal, both message
    steps) must never appear in the fake transport's call log when
    RECIPIENTS is empty -- only read-side routes may."""
    with _isolated_dirs():
        with _fake_env(recipients=()) as fake:
            rc = contract.run(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                               label="test-zero-write-calls", write_report_flag=False)
    assert rc == 0
    # Every write this package issues is a POST (invitation, start chat, send
    # message) or a DELETE (the withdrawal); every read is a GET (http.py's
    # own route builders) -- so "no write call issued" is exactly "no
    # non-GET method appears in the log".
    non_get_calls = [(m, p) for m, p in fake.calls if m != "GET"]
    assert non_get_calls == [], f"a write-shaped call reached the transport: {non_get_calls}"
    passed.append("PASS: with RECIPIENTS empty, zero write-shaped calls ever reach the transport")


def check_full_apply_with_named_recipients_sends_note_and_no_note_invitations(passed: list[str]) -> None:
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    recipient_b = al.Recipient(label="recipient-b", public_identifier="pid-b", owner="mahan", role="accept")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (recipient_a, recipient_b))
    p = f"/api/v1/{_ACCOUNT_ID}"
    routes[("POST", "/api/v1/users/invite")] = _resp(
        201, {"object": "UserInvitationSent", "invitation_id": "inv-123", "usage": 12}
    )
    with _isolated_dirs() as (_runs, fixtures_dir):
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_a, recipient_b))
        pinned = sorted(p.name for p in fixtures_dir.glob("*.json"))
    writes_passed = ledger._stages["writes"]._passed
    assert "write:invitation:note" in writes_passed
    assert "write:invitation:no_note" in writes_passed
    assert "invite_ok_with_note.json" in pinned
    assert "invite_ok_no_note.json" in pinned
    passed.append("PASS: with two named accept-cohort recipients, both invitations (note + no-note) send and pin their own fixture")


def check_invitation_and_start_chat_send_the_resolved_provider_id_not_public_identifier(
        passed: list[str]) -> None:
    """Regression lock, review finding 2026-09-18 ("Invitations and
    start-chat are sent with the public identifier where Unipile requires
    the ACo…/ADo… provider id"): `call.target` (`build_plan`) is always the
    recipient's `public_identifier` -- it must never reach the outgoing
    request body directly. The profile fetch is the only place this probe
    ever learns the real provider id; this asserts the write body actually
    carries THAT value, not the public identifier the allow-list matches
    on."""
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (recipient_a,))
    routes[("POST", "/api/v1/users/invite")] = _resp(
        201, {"object": "UserInvitationSent", "invitation_id": "inv-1"}
    )
    with _isolated_dirs():
        with _fake_env(recipients=(recipient_a,), transport_routes=routes) as fake:
            rc = contract.run(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                               label="test-provider-id", write_report_flag=False)
    assert rc == 0
    invite_bodies = [b for (m, path, b) in fake.bodies
                     if m == "POST" and path == "/api/v1/users/invite"]
    assert invite_bodies, "no invitation POST body was captured"
    for body in invite_bodies:
        # v1 names this field `provider_id`, and the account id rides in the
        # body too -- there is no account segment in the path any more.
        assert body["provider_id"] == "provider-recipient-a", body
        assert body["provider_id"] != "pid-a", \
            "the public_identifier must never be sent as provider_id"
        assert body["account_id"] == _ACCOUNT_ID, body
    start_chat_bodies = [b for (m, path, b) in fake.bodies
                         if m == "POST" and path == "/api/v1/chats"]
    assert start_chat_bodies, "no start-chat POST body was captured"
    assert isinstance(start_chat_bodies[0], http.Multipart), "POST /chats is multipart on v1"
    assert start_chat_bodies[0].fields["attendees_ids"] == ["provider-recipient-a"], \
        start_chat_bodies[0].fields
    assert start_chat_bodies[0].fields["account_id"] == _ACCOUNT_ID
    passed.append("PASS: invitation and start-chat writes carry the profile-resolved provider_id "
                   "in the request body, never the recipient's public_identifier")


def check_start_chat_stops_when_no_accept_recipient_is_first_degree(passed: list[str]) -> None:
    """Run 30: `POST /chats` to a 2nd-degree recipient is a refused 422. When
    this run's profile reads show no accept-cohort recipient at FIRST_DEGREE,
    start-chat stops `probe:precondition_missing` naming the distances and no
    POST /chats body ever leaves."""
    a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    b = al.Recipient(label="recipient-b", public_identifier="pid-b", owner="luka", role="accept")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (a, b),
                                 distances={"pid-a": "SECOND_DEGREE", "pid-b": "OUT_OF_NETWORK"})
    routes[("POST", "/api/v1/users/invite")] = _resp(
        201, {"object": "UserInvitationSent", "invitation_id": "inv-1"})
    with _isolated_dirs(), _fake_env(recipients=(a, b), transport_routes=routes) as fake:
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                         transport_routes=routes, recipients=(a, b))
    stopped = {s.id: s for s in ledger._stages["writes"]._stopped}
    assert stopped["write:message:start_chat"].reason == "probe:precondition_missing", stopped
    assert "first degree" in stopped["write:message:start_chat"].detail
    assert "pid-a=SECOND_DEGREE" in stopped["write:message:start_chat"].detail
    assert not [1 for (m, path, _) in fake.bodies if m == "POST" and path == "/api/v1/chats"], \
        "no start-chat may be issued to a non-first-degree recipient"
    passed.append("PASS: with no accept recipient at FIRST_DEGREE, start-chat stops precondition_missing "
                  "naming the distances and nothing is posted to /chats")


def check_start_chat_retargets_to_the_accept_recipient_who_is_first_degree(passed: list[str]) -> None:
    """The plan names accept[0] before anything is known; the accepts land in
    any order. When accept[0] is still 2nd degree and accept[1] is first
    degree, start-chat writes to accept[1]'s resolved provider id."""
    a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    b = al.Recipient(label="recipient-b", public_identifier="pid-b", owner="luka", role="accept")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (a, b),
                                 distances={"pid-a": "SECOND_DEGREE", "pid-b": "FIRST_DEGREE"})
    routes[("POST", "/api/v1/users/invite")] = _resp(
        201, {"object": "UserInvitationSent", "invitation_id": "inv-1"})
    with _isolated_dirs():
        with _fake_env(recipients=(a, b), transport_routes=routes) as fake:
            rc = contract.run(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                               label="test-retarget", write_report_flag=False)
    assert rc == 0
    start_chat_bodies = [body for (m, path, body) in fake.bodies
                         if m == "POST" and path == "/api/v1/chats"]
    assert len(start_chat_bodies) == 1, start_chat_bodies
    assert start_chat_bodies[0].fields["attendees_ids"] == ["provider-recipient-b"], \
        start_chat_bodies[0].fields
    passed.append("PASS: start-chat retargets to the accept recipient whose profile read is FIRST_DEGREE")


def check_invitation_stops_precondition_missing_when_profile_never_resolved_provider_id(
        passed: list[str]) -> None:
    """The other half of the same finding: a recipient IS named and IS
    allow-listed, but its `read:profile:*` row never passed this run (here:
    a 404) -- the invitation write must stop `probe:precondition_missing`
    naming the missing provider_id, never fall back to sending the public
    identifier as a guess."""
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    routes = dict(_base_routes())
    routes[("GET", "/api/v1/users/pid-a")] = _resp(404, {"status": 404, "type": "errors/not_found"})
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_a,))
    reads_stopped = {s.id: s for s in ledger._stages["reads"]._stopped}
    assert reads_stopped["read:profile:1"].reason == "probe:route_not_found", reads_stopped["read:profile:1"]
    note_stop = next(s for s in ledger._stages["writes"]._stopped if s.id == "write:invitation:note")
    assert note_stop.reason == "probe:precondition_missing", note_stop.reason
    assert "no provider_id was resolved" in note_stop.detail, note_stop.detail
    passed.append("PASS: when the profile fetch for a named recipient fails, the invitation write "
                   "stops probe:precondition_missing (no provider_id resolved), never sends the "
                   "public identifier as a fallback")


def check_invitation_without_invitation_id_is_indeterminate(passed: list[str]) -> None:
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (recipient_a,))
    routes[("POST", "/api/v1/users/invite")] = _resp(200, {"object": "Ambiguous"})
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_a,))
    stopped = {s.id: s.reason for s in ledger._stages["writes"]._stopped}
    assert stopped["write:invitation:note"] == "probe:indeterminate"
    passed.append("PASS: a 2xx invitation response with no invitation_id is classified probe:indeterminate, never a guessed pass")


def check_abandon_rule_stops_every_remaining_write_after_a_429(passed: list[str]) -> None:
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    recipient_b = al.Recipient(label="recipient-b", public_identifier="pid-b", owner="mahan", role="accept")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (recipient_a, recipient_b))
    routes[("POST", "/api/v1/users/invite")] = _resp(429, {"error": "rate limited"})
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_a, recipient_b))
    stopped = {s.id: s for s in ledger._stages["writes"]._stopped}
    assert stopped["write:invitation:note"].reason == "probe:api_error"
    assert stopped["write:invitation:no_note"].reason == "probe:precondition_missing"
    assert "429" in stopped["write:invitation:no_note"].detail
    passed.append("PASS: a 429 on one write abandons every remaining write this run (precondition_missing, signal named)")


def check_abandon_rule_triggers_from_a_read_response_too(passed: list[str]) -> None:
    """Regression lock, review finding 2026-09-18 ("the abandon signal is
    only inspected on write responses"): `_signals_abandon` reads a 429 or
    a checkpoint/restriction marker off ANY response body -- nothing about
    it is write-specific. Here `read:relations:before` (issued well before
    any write) comes back 429; every write this run must refuse under the
    ABANDON RULE even though none of them has failed on its own -- proving
    the signal was picked up off a READ, not a write, this time. Reads
    themselves keep going after the signal fires (the ABANDON RULE's
    consequence stays write-only, by design), which
    `read:relation_requests:before` passing right after the 429 confirms.
    """
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    recipient_b = al.Recipient(label="recipient-b", public_identifier="pid-b", owner="mahan", role="accept")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (recipient_a, recipient_b))
    routes[("GET", "/api/v1/users/relations")] = _resp(429, {"error": "rate limited"})
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_a, recipient_b))
    reads_stopped = {s.id: s for s in ledger._stages["reads"]._stopped}
    assert reads_stopped["read:relations:before"].reason == "probe:api_error", reads_stopped["read:relations:before"]
    assert "read:relation_requests:before" in ledger._stages["reads"]._passed
    writes_stopped = {s.id: s for s in ledger._stages["writes"]._stopped}
    for wid in ("write:invitation:note", "write:invitation:no_note",
                "write:message:start_chat", "write:message:send"):
        assert writes_stopped[wid].reason == "probe:precondition_missing", (wid, writes_stopped[wid].reason)
        assert "ABANDON RULE" in writes_stopped[wid].detail and "429" in writes_stopped[wid].detail, \
            writes_stopped[wid].detail
    passed.append("PASS: a 429 on a READ (read:relations:before, well before any write) abandons "
                   "every write this run just as a write's own 429 would -- the signal is not "
                   "write-specific, only its consequence is")


def check_withdrawal_resolves_request_id_from_relation_requests_before_and_succeeds(
        passed: list[str]) -> None:
    """Regression lock, review finding 2026-09-18 ("the withdrawal write can
    never execute -- nothing ever resolves a request id"): the withdraw_only
    recipient is never invited by this probe (round two F10), so the one
    request this probe's single withdrawal budget cancels can only be a
    request already pending against that recipient -- found here in
    `read:relation_requests:before`, matched on `user.public_identifier`."""
    recipient_c = al.Recipient(label="recipient-c", public_identifier="pid-c", owner="mahan", role="withdraw_only")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (recipient_c,))
    # The v1 InvitationSent item is FLAT: the recipient's slug is
    # `invited_user_public_id` on the item itself, not `user.public_identifier`.
    routes[("GET", "/api/v1/users/invite/sent")] = _resp(200, {
        "object": "InvitationList",
        "items": [{"object": "InvitationSent", "id": "inv-999", "date": "Sent 1 month ago",
                   "invited_user": "Recipient C", "invited_user_id": "provider-recipient-c",
                   "invited_user_public_id": "pid-c",
                   "parsed_datetime": "2026-08-18T00:00:00Z", "invitation_text": None}],
        "cursor": None,
    })
    routes[("DELETE", "/api/v1/users/invite/sent/inv-999")] = _resp(
        200, {"object": "InvitationCanceled"}
    )
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_c,))
    writes_stopped = {s.id: s.reason for s in ledger._stages["writes"]._stopped}
    assert "write:withdrawal:1" in ledger._stages["writes"]._passed, writes_stopped
    passed.append("PASS: the withdrawal resolves its invitation id from a pending v1 "
                   "InvitationSent item matched on invited_user_public_id in "
                   "read:relation_requests:before, and the DELETE cancel write succeeds")


def check_withdrawal_precondition_detail_names_missing_request_not_missing_recipient(
        passed: list[str]) -> None:
    """The stop-detail half of the same finding: with a withdraw_only
    recipient named but NO pending request found for it, the detail must
    name the real cause (no request id resolved), never the wrong "no
    recipient with role='withdraw_only' is named" message the old code
    always reported regardless of which case it actually was."""
    recipient_c = al.Recipient(label="recipient-c", public_identifier="pid-c", owner="mahan", role="withdraw_only")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (recipient_c,))
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_c,))
    wd = next(s for s in ledger._stages["writes"]._stopped if s.id == "write:withdrawal:1")
    assert wd.reason == "probe:precondition_missing", wd.reason
    assert "recipient-c" in wd.detail, wd.detail
    assert "no pending sent invitation" in wd.detail, wd.detail
    assert "no recipient with role='withdraw_only' is named" not in wd.detail, wd.detail
    passed.append("PASS: with a withdraw_only recipient named but no pending request found, the "
                   "withdrawal's stop detail names the missing request id, never the wrong "
                   "'no recipient is named' cause")


def check_seat_resolution_scopes_every_later_route_to_the_real_account_id(passed: list[str]) -> None:
    # Regression lock: ProbeClient.account_id must be updated the moment
    # assert_seat resolves it, or every account-scoped route after the
    # first would still be built against the client's construction-time
    # placeholder and this fake transport would raise on the mismatch.
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=True, seat=al.SEAT_LABEL)
    assert "read:relations:before" in ledger._stages["reads"]._passed
    passed.append("PASS: account-scoped routes (relations, chats, ...) resolve against the real account id, not the client's construction-time placeholder")


def check_seat_resolution_finds_the_pinned_seat_when_not_first_in_the_page(passed: list[str]) -> None:
    """Regression lock, review finding 2026-09-18 ("the seat pin only
    inspects items[0] of GET /accounts"): decisions.md 2026-09-18 09:49
    pins the throwaway by identifier precisely because the workspace holds
    more than one account -- the pinned seat must still resolve, and every
    later account-scoped read must still work, even when Unipile lists it
    SECOND, not first."""
    routes = dict(_base_routes())
    routes[("GET", "/api/v1/accounts")] = _resp(200, {
        "object": "AccountList", "items": [_WRONG_SEAT_ACCOUNT_BODY, _SEAT_ACCOUNT_BODY],
    })
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=True, seat=al.SEAT_LABEL,
                                          transport_routes=routes)
    assert "read:accounts:1" in ledger._stages["reads"]._passed
    assert "read:relations:before" in ledger._stages["reads"]._passed, (
        "an account-scoped read only resolves at all if the seat was actually found in the page"
    )
    passed.append("PASS: the pinned seat resolves even when it is not the first item in GET /accounts' page")


def check_non_2xx_read_response_is_still_pinned_as_a_sanitised_fixture(passed: list[str]) -> None:
    """Review fix, 2026-09-18 ("non-2xx responses are never pinned, so the
    real error taxonomy can never be diffed"): a real error response must
    reach a sanitised fixture on disk, not evaporate into a 300-character
    stop-detail string."""
    routes = dict(_base_routes())
    routes[("GET", "/api/v1/users/relations")] = _resp(
        429, {"error": "rate limited", "type": "errors/too_many_requests"})
    with _isolated_dirs() as (_runs, fixtures_dir):
        with _fake_env(recipients=(), transport_routes=routes):
            rc = contract.run(apply=True, reads_only=True, seat=al.SEAT_LABEL,
                               label="test-error-pin", write_report_flag=False)
        pinned = sorted(p.name for p in fixtures_dir.glob("*.json"))
        assert rc == 0
        assert "relations_page_429.json" in pinned, pinned
        fixture = json.loads((fixtures_dir / "relations_page_429.json").read_text())
    assert fixture["status"] == 429
    assert fixture["body"]["error"] == "rate limited"
    passed.append("PASS: a real non-2xx READ response is sanitised and pinned under its own "
                   "status-suffixed fixture name, never only summarised in the stop detail")


def check_non_2xx_write_response_is_still_pinned_as_a_sanitised_fixture(passed: list[str]) -> None:
    """The write-side half of the same finding: a real 422/429/5xx on a
    WRITE call must be pinned too -- WPU3's own inferred taxonomy this
    package exists to check reality against is overwhelmingly write-side
    error shapes (invite_422_*, 429_provider_too_many_requests, ...)."""
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (recipient_a,))
    routes[("POST", "/api/v1/users/invite")] = _resp(
        422, {"type": "errors/cannot_resend_yet", "title": "Cannot resend an invitation yet"})
    with _isolated_dirs() as (_runs, fixtures_dir):
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_a,))
        pinned = sorted(p.name for p in fixtures_dir.glob("*.json"))
    stopped = {s.id: s.reason for s in ledger._stages["writes"]._stopped}
    assert stopped["write:invitation:note"] == "probe:api_error", stopped
    assert "invite_ok_with_note_422.json" in pinned, pinned
    passed.append("PASS: a real non-2xx WRITE response is sanitised and pinned too, never discarded")


def check_network_error_pins_no_fixture_there_is_nothing_real_to_sanitise(passed: list[str]) -> None:
    """The one exclusion: `probe:network_error` (status == 0) means no HTTP
    response ever arrived at all -- nothing exists to sanitise or pin for
    THAT call, unlike every other stop reason. (The other reads in this
    plan still resolve against the client's unresolved placeholder account
    id and pin their own fixtures -- a separate, already-documented gap;
    this check isolates the one call that actually got no response.)"""
    # Only the seat read is registered. Every other read in the plan builds a
    # path that does NOT depend on the account id under v1 (the id is a query
    # param), so if the seat gate ever stopped holding, those reads would
    # reach this fake transport and raise on an unexpected call -- a louder
    # regression lock than the v2-era `/api/v1//chats` placeholders this used
    # to register, which only existed because the account id was in the path.
    routes = {
        ("GET", "/api/v1/accounts"): http.Response(status=0, body=None, text="", headers={},
                                                     error="dns failure"),
    }
    with _isolated_dirs() as (_runs, fixtures_dir):
        with _fake_env(recipients=(), transport_routes=routes):
            contract.run(apply=True, reads_only=True, seat=al.SEAT_LABEL,
                         label="test-network-error", write_report_flag=False)
        pinned = sorted(p.name for p in fixtures_dir.glob("*.json"))
    assert not any(name.startswith("accounts_list") for name in pinned), pinned
    passed.append("PASS: a network error (no HTTP response at all) pins no fixture for that call, "
                   "nothing real exists to sanitise")


def check_api_error_stop_detail_is_sanitised_never_the_raw_response(passed: list[str]) -> None:
    """Review fix, 2026-09-18 ("raw Unipile response text bypasses the
    sanitiser into committed run reports"): `Stop.detail` reaches the same
    committed run report a fixture does (`extra.calls[].detail`) -- it must
    never carry a raw secret or an unsanitised body verbatim."""
    routes = dict(_base_routes())
    routes[("GET", "/api/v1/users/relations")] = _resp(500, {
        "error": "boom",
        "authorization": "Bearer test-key-should-never-appear-anywhere",
    })
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=True, seat=al.SEAT_LABEL,
                                          transport_routes=routes)
    stop = next(s for s in ledger._stages["reads"]._stopped if s.id == "read:relations:before")
    assert stop.reason == "probe:api_error", stop.reason
    assert "test-key-should-never-appear-anywhere" not in stop.detail, stop.detail
    passed.append("PASS: an api_error's ledger stop detail is sanitised (secret keys/values "
                   "redacted) exactly like a fixture, never the raw response text or body")


def check_taxonomy_stage_stops_missing_and_mismatched_keys_not_just_a_tally(passed: list[str]) -> None:
    """Review fix, 2026-09-18 ("the taxonomy stage never stops a row, so
    its two reason codes are dead and missing fixtures are only a
    tally"): a key with no real fixture pinned this run must stop
    probe:no_real_fixture, and a key whose real shape violates a must_have
    path must stop probe:shape_mismatch -- never a silent pass_on recorded
    at capture time, before the diff was even computed."""
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=True, seat=al.SEAT_LABEL)
    taxonomy_stage = ledger._stages["taxonomy"]
    stopped = {s.id: s.reason for s in taxonomy_stage._stopped}
    # RECIPIENTS is empty -- profile/invite_ok/start_chat/send_message never
    # got a real fixture pinned this invocation at all.
    for key in ("profile", "invite_ok", "start_chat", "send_message"):
        assert stopped.get(key) == "probe:no_real_fixture", (key, stopped.get(key))
    # `invites_sent`: the fake sent-list page answers `cursor: null` where
    # WPU3's invented v2-era `invites_sent_page.json` assumed a string -- a
    # genuine type blocker, which must STOP the row rather than pass it.
    assert stopped.get("invites_sent") == "probe:shape_mismatch", stopped.get("invites_sent")
    # `accounts_list`, by contrast, IS the real v1 AccountList shape in these
    # fakes and passes -- proof the stop above is a real disagreement rather
    # than the stage stopping everything it is handed.
    assert "accounts_list" in taxonomy_stage._passed, taxonomy_stage._passed
    taxonomy_stage.balance()  # raises LedgerError on any imbalance
    passed.append("PASS: the taxonomy stage stops probe:no_real_fixture / probe:shape_mismatch "
                   "per Expectation key, never a silent pass_on recorded before the diff runs")


def check_flags_are_actually_recorded_reviving_stage_flag(passed: list[str]) -> None:
    """Review fix, 2026-09-18 ("Stage.flag() is never called anywhere in
    the package, so the entire FLAGS vocabulary is dead"): Q5's own signal
    (probe:usage_percent_present/absent) and the taxonomy stage's positive/
    diff signals (probe:shape_confirmed/probe:contract_diff) must actually
    be recorded as flags, not merely described in a docstring."""
    recipient_a = al.Recipient(label="recipient-a", public_identifier="pid-a", owner="luka", role="accept")
    recipient_b = al.Recipient(label="recipient-b", public_identifier="pid-b", owner="mahan", role="accept")
    routes = _add_profile_routes(dict(_base_routes()), _ACCOUNT_ID, (recipient_a, recipient_b))
    routes[("POST", "/api/v1/users/invite")] = _resp(
        201, {"object": "UserInvitationSent", "invitation_id": "inv-123", "usage": 42}
    )
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL,
                                          transport_routes=routes, recipients=(recipient_a, recipient_b))
    writes_flags = {f.id: f.reason for f in ledger._stages["writes"]._flags}
    assert writes_flags.get("write:invitation:note") == "probe:usage_percent_present", writes_flags
    taxonomy_flags = {f.id: f.reason for f in ledger._stages["taxonomy"]._flags}
    assert taxonomy_flags.get("invite_ok") in ("probe:contract_diff", "probe:shape_confirmed"), taxonomy_flags
    passed.append("PASS: probe:usage_percent_present/absent and the taxonomy stage's "
                   "contract_diff/shape_confirmed flags are actually recorded -- Stage.flag() is no longer dead code")


def check_budget_exhaustion_from_a_prior_report_stops_reads_too(passed: list[str]) -> None:
    """Regression lock for this unit's own discovered gotcha: a prior
    *wpu3b*.json report with no `report.budgets.spent` key (exactly the
    shape of the real, pre-existing `2026-09-18-wpu3b-part-a.json`) makes
    `Budgets.from_runs` fail closed and charge every kind's FULL cap --
    so a run pointed at a runs directory containing such a file must stop
    every row, reads included, on `probe:budget_exhausted`, never silently
    treat the unreadable prior report as zero spend."""
    with _isolated_dirs() as (runs_dir, _fixtures_dir):
        (runs_dir / "2026-09-18-wpu3b-legacy-unknown.json").write_text(json.dumps({
            "tool": "linkedin", "run_id": "2026-09-18-wpu3b-legacy-unknown", "report": {"totals": {}},
        }))
        ledger = _run_and_capture_ledger(apply=True, reads_only=True, seat=al.SEAT_LABEL)
    stopped = {s.id: s.reason for s in ledger._stages["reads"]._stopped}
    assert stopped.get("read:accounts:1") == "probe:budget_exhausted", stopped
    assert ledger._stages["reads"]._passed == {}
    passed.append("PASS: a pre-existing *wpu3b*.json report with no budgets.spent key and no reconciliation fail-closes the WHOLE budget (reads included), matching allowlist.py's own tested rule")


def check_reconciled_legacy_report_seeds_zero_by_name(passed: list[str]) -> None:
    """The one named exception: a report listed in `allowlist.RECONCILED_REPORTS`
    (today only the real `2026-09-18-wpu3b-part-a.json`, reconciled by an
    operator decision on record) seeds the spend recorded FOR IT there -- 0
    against every kind -- instead of the fail-closed cap, so the same
    part-a-shaped file under that exact name no longer stops the seat read."""
    with _isolated_dirs() as (runs_dir, _fixtures_dir):
        (runs_dir / "2026-09-18-wpu3b-part-a.json").write_text(json.dumps({
            "run": "2026-09-18-wpu3b-part-a", "stages": {"reads": {}}, "totals": {"passed": 16},
        }))
        budgets = al.Budgets.from_runs(runs_dir)
    assert all(budgets.spent.get(k, 0) == 0 for k in budgets.cap), budgets.spent
    assert budgets.remaining("accounts_list") == 1 and budgets.remaining("invitation") == 2, budgets.spent
    assert "2026-09-18-wpu3b-part-a.json" in al.RECONCILED_REPORTS
    passed.append("PASS: the by-name reconciled part-a report seeds 0 spend for every kind; an unreconciled legacy report still fail-closes")


def check_report_extra_carries_the_required_keys_in_order(passed: list[str]) -> None:
    with _isolated_dirs() as (runs_dir, _fixtures_dir):
        with _fake_env(recipients=()):
            rc = contract.run(apply=False, reads_only=False, seat=None, label="test-extra",
                               write_report_flag=True)
        assert rc == 0
        report_path = next(runs_dir.glob("*test-extra*.json"))
        report = json.loads(report_path.read_text())
    extra = report["report"]
    expected_order = [
        "seat", "allowlist", "detection_lag_gate", "budgets", "calls",
        "sent_list_shows_probe_invitations", "contract_diffs", "answers",
        "re_estimate_input", "not_run", "governor_exception",
    ]
    positions = [list(extra.keys()).index(k) for k in expected_order]
    assert positions == sorted(positions), list(extra.keys())
    for q in ("Q5", "Q7", "Q10", "Q14"):
        assert q in extra["answers"], extra["answers"]
    passed.append("PASS: the run report's extra carries seat/allowlist/detection_lag_gate/budgets/calls/.../answers/re_estimate_input/not_run/governor_exception in the required order, with all four PRD answers present")


def check_plan_prints_the_v1_method_and_path_of_every_row(passed: list[str]) -> None:
    """`--plan`'s whole job after run 23 is to let the orchestrator eyeball
    the route table BEFORE a live run. Every planned row must therefore
    print a real `METHOD /api/v1/...` line, and not one of them may carry a
    v2 shape (the account id as a path segment, `/users/me/...`,
    `/inboxes/...`, `/webhooks/conversations/`).

    The lines are checked against `contract.plan_routes` rather than
    scraped loosely, so a row that silently stopped printing its route
    fails here instead of passing on a substring match.
    """
    import io
    import contextlib

    buf = io.StringIO()
    with _isolated_dirs(), _fake_env(recipients=al.RECIPIENTS) as fake:
        with contextlib.redirect_stdout(buf):
            rc = contract.run(apply=False, reads_only=False, seat=None, label="test-plan-routes",
                               write_report_flag=False)
    assert rc == 0
    assert fake.calls == [], fake.calls
    out = buf.getvalue()

    budgets = al.Budgets()
    plan = contract.build_plan(budgets, account_id=None, recipients=al.RECIPIENTS)
    routes = contract.plan_routes(plan)
    assert set(routes) == {c.id for c in plan}, "every planned row must resolve a route to print"

    for call in plan:
        line = http.format_route(routes[call.id])
        assert line in out, (call.id, line)
        method, path = routes[call.id][0], routes[call.id][1]
        assert method in ("GET", "POST", "DELETE"), (call.id, method)
        assert path.startswith("/api/v1/"), (call.id, path)
        assert contract.PLAN_ACCOUNT_ID not in path or path.startswith("/api/v1/accounts/"), (
            call.id, path, "only /accounts/{id} may carry an account id in its path on v1")
        for v2_shape in ("/users/me/", "/inboxes/", "/webhooks/conversations/",
                          "/relation-requests"):
            assert v2_shape not in path, (call.id, path, v2_shape)
    passed.append("PASS: --plan prints a real v1 METHOD+path line for every planned row, and no "
                   "row carries a v2 route shape (account-in-path, /users/me/, /inboxes/, "
                   "/webhooks/conversations/)")


def check_plan_names_the_v1_routes_the_live_run_will_actually_issue(passed: list[str]) -> None:
    """The exact route table, spelled out once. A change to any of these is
    a change to what a live `--apply` sends to a real LinkedIn account, and
    must be a deliberate edit to this list."""
    budgets = al.Budgets()
    plan = contract.build_plan(budgets, account_id=None, recipients=al.RECIPIENTS)
    routes = contract.plan_routes(plan)
    table = {cid: (r[0], r[1]) for cid, r in routes.items()}
    assert table == {
        "read:accounts:1": ("GET", "/api/v1/accounts"),
        "read:account:1": ("GET", f"/api/v1/accounts/{contract.PLAN_ACCOUNT_ID}"),
        "read:account:2": ("GET", f"/api/v1/accounts/{contract.PLAN_ACCOUNT_ID}"),
        "read:profile:1": ("GET", "/api/v1/users/iyadbugaighis"),
        "read:profile:2": ("GET", "/api/v1/users/lukaeric"),
        "read:profile:3": ("GET", "/api/v1/users/filip-kocanovic"),
        "read:relations:before": ("GET", "/api/v1/users/relations"),
        "read:relation_requests:before": ("GET", "/api/v1/users/invite/sent"),
        "read:relation_requests:after": ("GET", "/api/v1/users/invite/sent"),
        "read:chats:1": ("GET", "/api/v1/chats"),
        "read:chat_messages:1": ("GET", f"/api/v1/chats/{contract.PLAN_CHAT_ID}/messages"),
        "read:webhooks:1": ("GET", "/api/v1/webhooks"),
        "write:invitation:note": ("POST", "/api/v1/users/invite"),
        "write:invitation:no_note": ("POST", "/api/v1/users/invite"),
        "write:withdrawal:1": ("DELETE",
                                f"/api/v1/users/invite/sent/{contract.PLAN_INVITATION_ID}"),
        "write:message:start_chat": ("POST", "/api/v1/chats"),
        "write:message:send": ("POST", f"/api/v1/chats/{contract.PLAN_CHAT_ID}/messages"),
    }, table
    passed.append("PASS: the planned v1 route table is exactly the 16 rows verified against "
                   "Unipile's own v1 reference pages")


def check_report_records_the_route_table_and_the_webhook_substitution(passed: list[str]) -> None:
    """The v2-only `GET /webhooks/conversations/` row has no v1 equivalent,
    so the plan issues `GET /api/v1/webhooks` instead. A substitution that
    lives only in a code comment is one a reader of the run report cannot
    see -- it has to be IN the report, alongside the route table itself, or
    WPU12 stage 0 test 11 could read this run as having pinned a
    delivery-log shape it never saw."""
    with _isolated_dirs() as (runs_dir, _fixtures_dir):
        with _fake_env(recipients=al.RECIPIENTS):
            rc = contract.run(apply=False, reads_only=False, seat=None, label="test-route-table",
                               write_report_flag=True)
        assert rc == 0
        report = json.loads(next(runs_dir.glob("*test-route-table*.json")).read_text())
    extra = report["report"]

    rows = {row["id"]: row["route"] for row in extra["route_table"]}
    assert rows["read:webhooks:1"] == "GET /api/v1/webhooks", rows["read:webhooks:1"]
    assert rows["write:invitation:note"].startswith("POST /api/v1/users/invite"), rows
    for route in rows.values():
        assert "/api/v1/" in route, route
        assert "/users/me/" not in route and "/inboxes/" not in route, route

    subs = extra["route_substitutions"]
    assert len(subs) == 1, subs
    assert subs[0]["planned"] == "GET /webhooks/conversations/"
    assert subs[0]["issued"] == "GET /api/v1/webhooks"
    assert subs[0]["row"] == "read:webhooks:1"
    assert "delivery-log" in subs[0]["why"] or "DELIVERY-LOG" in subs[0]["why"]
    assert "still unpinned" in subs[0]["why"]
    passed.append("PASS: the run report carries the full v1 route table and names the "
                   "webhook-conversations -> /api/v1/webhooks substitution, saying plainly that "
                   "the delivery-log shape stays unpinned")


def check_ledger_law_arrived_equals_passed_plus_stopped(passed: list[str]) -> None:
    with _isolated_dirs():
        ledger = _run_and_capture_ledger(apply=True, reads_only=False, seat=al.SEAT_LABEL)
    ledger.balance()  # raises LedgerError on any imbalance
    passed.append("PASS: a full (faked) apply run balances every stage -- arrived = passed + stopped")


def check_no_secret_ever_reaches_a_pinned_fixture(passed: list[str]) -> None:
    routes = dict(_base_routes())
    routes[("GET", "/api/v1/users/relations")] = _resp(
        200, {"object": "UserRelationsList", "items": [], "cursor": None,
              "x-api-key": "should-never-survive", "authorization": "Bearer leaked"}
    )
    with _isolated_dirs() as (_runs, fixtures_dir):
        with _fake_env(recipients=()):
            contract.run(apply=True, reads_only=True, seat=al.SEAT_LABEL,
                         label="test-secret", write_report_flag=False)
        text = "\n".join(p.read_text() for p in fixtures_dir.glob("*.json"))
    assert "should-never-survive" not in text
    assert "Bearer leaked" not in text
    assert "test-key-should-never-appear-anywhere" not in text
    passed.append("PASS: no secret value (the fake API key, a stray x-api-key/authorization field) ever reaches a pinned fixture")


def run() -> list[str]:
    passed: list[str] = []
    _before = _real_fixture_digest()

    # Every sibling unit's own suite, re-run here so one command proves the
    # whole package. Each raises AssertionError on its own first failure,
    # exactly like this file's own checks -- no double-guarding needed.
    # Three siblings share one contract: `run()` returns the "PASS: ..."
    # labels and raises AssertionError on the first failure -- extend
    # `passed` directly, exactly like this file's own checks.
    for mod in (test_allowlist, test_http, test_taxonomy):
        passed.extend(mod.run())

    # `test_sanitise.run()` has a DIFFERENT, deliberately documented
    # contract (its own docstring: "returns the failures ... used directly
    # by U4's aggregator"): it returns FAILURES, and an empty list means
    # every one of its `_TESTS` passed. Treating that list the way the
    # other three are treated would silently count zero passes on success
    # and silently swallow real failures as if they were pass labels --
    # so it gets its own branch, not `passed.extend(...)`.
    sanitise_failures = test_sanitise.run()
    if sanitise_failures:
        raise AssertionError("test_sanitise: " + "; ".join(sanitise_failures))
    passed.append(f"PASS: {len(test_sanitise._TESTS)} check(s) in test_sanitise.py (via run()'s empty-failures contract)")

    check_build_plan_shape_with_no_recipients(passed)
    check_build_plan_reads_come_before_writes_except_the_after_read(passed)
    check_build_plan_sizes_profile_reads_to_recipient_count(passed)
    check_build_plan_caps_profile_reads_at_the_budget_cap(passed)
    check_build_plan_assigns_note_and_no_note_to_the_first_two_accept_recipients(passed)
    check_build_plan_never_targets_withdrawal_at_an_accept_cohort_recipient(passed)
    check_plan_mode_issues_zero_calls(passed)
    check_plan_mode_stops_every_row_dry_run(passed)
    check_plan_mode_persists_a_balanced_report(passed)
    check_apply_without_matching_seat_refuses_before_any_call(passed)
    check_apply_without_env_secrets_refuses_before_any_call(passed)
    check_seat_mismatch_stops_every_row_in_both_stages(passed)
    check_write_refuses_when_seat_read_never_resolved_not_just_mismatched(passed)
    check_reads_also_refuse_when_seat_read_never_resolved(passed)
    check_reads_only_with_recipients_empty_stops_every_write_not_allowlisted(passed)
    check_reads_only_with_a_named_recipient_still_never_issues_the_write_call(passed)
    check_reads_pass_and_pin_fixtures_when_recipients_is_empty(passed)
    check_writes_stop_not_allowlisted_when_recipients_is_empty(passed)
    check_no_transport_call_issued_for_a_not_allowlisted_write(passed)
    check_full_apply_with_named_recipients_sends_note_and_no_note_invitations(passed)
    check_invitation_and_start_chat_send_the_resolved_provider_id_not_public_identifier(passed)
    check_invitation_stops_precondition_missing_when_profile_never_resolved_provider_id(passed)
    check_invitation_without_invitation_id_is_indeterminate(passed)
    check_abandon_rule_stops_every_remaining_write_after_a_429(passed)
    check_abandon_rule_triggers_from_a_read_response_too(passed)
    check_withdrawal_resolves_request_id_from_relation_requests_before_and_succeeds(passed)
    check_withdrawal_precondition_detail_names_missing_request_not_missing_recipient(passed)
    check_seat_resolution_scopes_every_later_route_to_the_real_account_id(passed)
    check_seat_resolution_finds_the_pinned_seat_when_not_first_in_the_page(passed)
    check_non_2xx_read_response_is_still_pinned_as_a_sanitised_fixture(passed)
    check_non_2xx_write_response_is_still_pinned_as_a_sanitised_fixture(passed)
    check_network_error_pins_no_fixture_there_is_nothing_real_to_sanitise(passed)
    check_api_error_stop_detail_is_sanitised_never_the_raw_response(passed)
    check_taxonomy_stage_stops_missing_and_mismatched_keys_not_just_a_tally(passed)
    check_flags_are_actually_recorded_reviving_stage_flag(passed)
    check_budget_exhaustion_from_a_prior_report_stops_reads_too(passed)
    check_reconciled_legacy_report_seeds_zero_by_name(passed)
    check_report_extra_carries_the_required_keys_in_order(passed)
    check_plan_prints_the_v1_method_and_path_of_every_row(passed)
    check_plan_names_the_v1_routes_the_live_run_will_actually_issue(passed)
    check_report_records_the_route_table_and_the_webhook_substitution(passed)
    check_ledger_law_arrived_equals_passed_plus_stopped(passed)
    check_no_secret_ever_reaches_a_pinned_fixture(passed)
    check_start_chat_stops_when_no_accept_recipient_is_first_degree(passed)
    check_start_chat_retargets_to_the_accept_recipient_who_is_first_degree(passed)
    assert _real_fixture_digest() == _before, "a check modified fixtures/unipile/real/ -- WPU3b evidence must never be rewritten by tests"
    passed.append("PASS: fixtures/unipile/real/ is byte-identical before and after the whole suite")
    return passed


def main() -> int:
    try:
        passed = run()
    except AssertionError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for line in passed:
        print(line)
    print(f"PASS: {len(passed)} check(s) across the whole tools/linkedin/probe/ package")
    return 0


if __name__ == "__main__":
    sys.exit(main())
