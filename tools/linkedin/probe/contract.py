"""
tools/linkedin/probe/contract.py — WPU3b unit U4: the CLI, the only code in
this package that touches the network, the run report, the pinned fixtures'
last mile, and the PRD's four answers (`context/process/12-linkedin-engine-prd.md`
§10.2 WPU3b, §11.2, round-one review F15, round-two review F10).

**Every route this file sequences is Unipile v1** (base `UNIPILE_DSN` +
`/api/v1`, `X-API-KEY` header, `account_id` as a query param on GET/DELETE
and a body field on POST). Run 23 (`runs/2026-09-18-wpu3b-23.json`) proved
the v2 account-in-path routes an earlier draft built 404 on our tenant —
v2 is a separate API with a separate organisation and key, and we are not
on it. `http.py`'s own module docstring carries the finding in full, and
each route builder there cites the v1 reference page it was verified
against. One row in this plan is a SUBSTITUTION rather than a
re-spelling: `GET /webhooks/conversations/` has no v1 equivalent at all,
so the plan issues `GET /api/v1/webhooks` and every run report says so in
`extra.route_substitutions` (see `ROUTE_SUBSTITUTIONS` below) — the
delivery-log shape stays genuinely unpinned rather than quietly marked
answered.

This file OWNS nothing about what a call means (`allowlist.py`), how a call
is shaped or sent (`http.py`), what "clean" means for a fixture
(`sanitise.py`), or how a real fixture is compared to WPU3's inferred one
(`taxonomy.py`) — it only sequences those four modules against the ledger
law, in the order PRD §10.2 WPU3b specifies, and persists the result.

**Dry run is the default, always.** `--plan` (or no flag at all) issues
ZERO network calls; `--apply` is required to touch Unipile, and even then a
write only ever reaches the wire when its target passes `allowlist`'s own
checks and its kind still has budget left. Nothing here invents a
recipient, retries a write, or widens a cap "just this once" — see
`reasons.py`'s own docstring for why a stop is silent success one layer
down and a pass needs no announcement.

**The one fact this file discovered that none of U1/U2/U3 could have.**
`allowlist.Budgets.from_runs(RUNS_DIR)`, pointed at the REAL
`tools/linkedin/runs/` directory (every test of it in `test_allowlist.py`
uses a `TemporaryDirectory` instead), finds `2026-09-18-wpu3b-part-a.json`
already sitting there — a real, committed run report whose name matches the
`*wpu3b*.json` glob but which predates this whole package's `Budgets`
shape entirely (it carries no `report.budgets.spent` key, and no
`report.calls` ledger either, because Part A was a hand-rolled probe script
that never imported `allowlist.py` or `tools.ingest.ledger`). `from_runs`'s
own documented, tested fail-closed rule for a report it cannot make sense
of — "counted as though it alone had spent every kind's full cap" —
therefore charges Part A's report as having spent the ENTIRE cap of every
read and write kind this module tracks, before this run issues a single
call. This is `allowlist.py`'s own designed, tested behaviour (not a bug
this file can fix without touching a module outside its ownership, and not
something this file works around by renaming or reshaping that historical
report, which would mean guessing numbers for a run that used a different
accounting system entirely) — it is reported plainly in every run's
`extra.budgets` and `extra.known_issue_budget_seed`. Named again in this
file's own module docstring so nobody re-discovers it by surprise:
**Resolved 2026-09-18 13:30 (operator decision, loop-ledger.md): Part A's
report is reconciled BY NAME in `allowlist.RECONCILED_REPORTS` with a
hand-read spend of 0 against every kind this budget tracks (it ran before
any seat existed: organisation-level reads and one hosted-auth link, no
invitation, message, withdrawal or profile fetch). Not a glob change, not a
rewrite of the historical report.**

**Review fix, 2026-09-18 (round one): `spent` was cumulative and
self-compounding.** `allowlist.Budgets.to_dict()` used to put the same
cumulative `spent` dict into every report, and `from_runs` summed that
cumulative field across every `*wpu3b*.json` report — so each new report
already contained every earlier report's spend, and got counted again on
top of it (measured on disk: five reports compounded 2 -> 4 -> 8 -> 16 ->
32 for `invitation` alone, with zero real Unipile calls ever issued). Fixed
by splitting `Budgets.spent` (cumulative, informational) from
`Budgets.charged_this_run` (this invocation's own charges only) —
`to_dict()` now persists both, but `from_runs` sums only `spent_this_run`.

**Review fix, 2026-09-18 (round two): the fail-closed seed itself was
permanent and unbounded.** The five reports the round-one fix left behind
(written under the old buggy shape, so none of them carries
`spent_this_run`) were, like Part A, fail-closed at the full cap each —
6 reports total, forever, since none of that math changes as new reports
are added. `from_runs` now checks one more thing FIRST, before falling
back to that fail-closed default: whether a report's own `report.calls`
ledger PROVES every one of its rows stopped at a gate that runs strictly
before `budgets.charge()` (`allowlist._proven_zero_spend` —
dry_run/budget_exhausted/not_allowlisted/precondition_missing, never
`passed` or a post-charge reason). Checked against the five reports this
was filed against: every single row in every one of them stopped for
exactly such a reason, so they now seed zero, not a guessed number and not
a fail-closed cap — evidence read off the report itself, nothing more.
Part A has no `report.calls` to read that evidence from at all (a
completely different report shape), so it alone is still fail-closed at
the full cap — until it was reconciled by name (2026-09-18 13:30), same
paragraph as above. `Budgets.remaining()` also now clamps at zero rather
than returning a negative "exhausted six times over" number, which was
never a real quantity.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from tools.ingest.ledger import Ledger
from tools.ingest.report import now_iso, write_report

from . import allowlist
from . import http as transport
from . import reasons
from . import sanitise
from . import taxonomy

RUNS_DIR = Path(__file__).resolve().parents[1] / "runs"  # tools/linkedin/runs
FIXTURES_DIR = sanitise.REAL_DIR  # tools/linkedin/fixtures/unipile/real

# The one seat-visible signal that makes the run STOP sending, not merely
# fail this one write (PRD §10.2 WPU3b's "ABANDON RULE"). Best-effort
# substring matching over whatever the response body actually says, since
# no fixture has ever shown Unipile's real checkpoint/restriction body shape
# to this package yet — this is exactly the kind of thing a real trigger
# would let a future pass tighten, not something to guess a schema for now.
_ABANDON_SIGNAL_MARKERS = ("checkpoint", "account_restricted", "restricted")


@dataclass(frozen=True)
class PlannedCall:
    id: str          # ledger row id, unique, e.g. "read:relations:1", "write:invitation:note"
    stage: str       # "reads" | "writes"
    kind: str        # the budget kind (allowlist.READ_BUDGET / WRITE_BUDGET key)
    describe: str    # the --plan line
    fixture: str     # the real/ fixture name it pins
    target: str | None  # recipient public_identifier for a write, None for a read


# Plan-time stand-ins for the facts a live run resolves as it goes. Chosen to
# survive `urllib.parse.quote` unchanged (no braces, no spaces) so a `--plan`
# line reads as a real path rather than a percent-encoded one, and chosen to
# be obviously not-a-real-id so nobody mistakes a plan line for an
# observation. NONE of these is ever sent: `--plan` issues zero calls, and a
# live run builds every route from the real value it resolved.
PLAN_ACCOUNT_ID = "ACCOUNT_ID"
PLAN_PROVIDER_ID = "PROVIDER_ID"
PLAN_CHAT_ID = "CHAT_ID"
PLAN_INVITATION_ID = "INVITATION_ID"

# What replaced what, and why — carried in every run report's own
# `extra.route_substitutions` so the substitution is on the record rather
# than only in a code comment.
ROUTE_SUBSTITUTIONS: tuple[dict[str, str], ...] = (
    {
        "planned": "GET /webhooks/conversations/",
        "issued": "GET /api/v1/webhooks",
        "row": "read:webhooks:1",
        "why": (
            "PRD §10.2 WPU3b's own plan named the webhook DELIVERY LOG route, which exists "
            "only on Unipile v2 (a separate API, separate org, separate key — our key answers "
            "401 api/invalid_credentials there). Unipile's v1 reference has no delivery-log "
            "endpoint of any kind. GET /api/v1/webhooks "
            "(https://developer.unipile.com/reference/webhookscontroller_listwebhooks.md) is "
            "the nearest real v1 route: it pins the webhook REGISTRATION shape WPU6's ingress "
            "reads. The DELIVERY-LOG shape is therefore still unpinned — WPU12 stage 0 test 11 "
            "does not get its answer from this run, and must not be read as if it did."
        ),
    },
)


def plan_routes(plan: list["PlannedCall"]) -> dict[str, tuple]:
    """`{call.id: route tuple}` for every planned call, built the same way
    `run()` builds them — through `_route_for` against a real `ProbeClient`
    — but with `PLAN_*` stand-ins for the ids a live run resolves at run
    time.

    Going through `_route_for` rather than re-listing the routes is the
    whole point: a `--plan` line that was written out separately could drift
    from what the run actually issues, and the plan exists precisely so the
    v1 routes can be eyeballed BEFORE a live run. A row whose route cannot
    be built even with placeholders (there is none today) is simply absent
    from the map, and the caller prints `(route resolved at run time)`.
    """
    client = transport.ProbeClient("https://DSN", "", account_id=PLAN_ACCOUNT_ID,
                                    transport=_refuse_transport)
    context = {
        "plan": True,  # plan mode: routes are printed for the planned target, nothing is issued
        "account_id": PLAN_ACCOUNT_ID,
        "first_chat_id": PLAN_CHAT_ID,
        "message_chat_id": PLAN_CHAT_ID,
        "withdrawable_invitation_id": PLAN_INVITATION_ID,
        "provider_ids": {c.target: PLAN_PROVIDER_ID for c in plan if c.target},
    }
    routes: dict[str, tuple] = {}
    for call in plan:
        route = _route_for(client, call, context)
        if route is not None:
            routes[call.id] = route
    return routes


def _refuse_transport(*args, **kwargs):
    """The transport `plan_routes`' throwaway client is built with. Nothing
    in plan mode may ever reach a socket, and a client that CANNOT is a
    stronger statement than one that merely is not asked to."""
    raise AssertionError("plan mode must never issue a call")


def _letters(n: int) -> list[str]:
    alphabet = "abcdefghijklmnopqrstuvwxyz"
    return [alphabet[i] if i < len(alphabet) else f"x{i}" for i in range(n)]


def build_plan(budgets: allowlist.Budgets, *, account_id: str | None,
               recipients: tuple) -> list[PlannedCall]:
    """The fixed structural plan PRD §10.2 WPU3b describes, in its own
    numbered order (reads first, so a bad seat is caught before any write).

    Row COUNTS for the fixed-slot kinds (invitation, message, withdrawal)
    come from `budgets.cap[kind]` — the PRD's own static ceiling (2, 2, 1)
    — never from `budgets.remaining(kind)`: the point of `--plan` is to show
    the full intended shape of the package every time, so a second
    invocation's plan reads identically to the first even after the first
    has spent real budget. Live budget enforcement (a call already at cap
    stops `probe:budget_exhausted`) happens once, at execution time, in
    `main()` — never twice, and never here.

    Row counts for `profile` are the one exception: profile fetches are
    inherently per-recipient (PRD: "per recipient (<=6 total)"), so the
    count is `min(len(recipients), budgets.cap["profile"])`, sourced from
    `budgets.cap` rather than a literal `6` so this file never duplicates a
    number `allowlist.py` already owns.

    `account_id` is accepted for symmetry with what a caller resolves after
    step 1 and for a future row that might need to describe it, but no row
    built here actually requires it — every route that needs an account id
    is built by `contract.py`'s execution loop against a live `ProbeClient`,
    never baked into a `PlannedCall` at plan time.
    """
    del account_id  # accepted for the documented reason above; unused today.
    calls: list[PlannedCall] = []

    # ---- READS ----------------------------------------------------------
    calls.append(PlannedCall(
        id="read:accounts:1", stage="reads", kind="accounts_list",
        describe="GET /accounts -> assert_seat() resolves the pinned throwaway's account id",
        fixture="accounts_list.json", target=None,
    ))
    calls.append(PlannedCall(
        id="read:account:1", stage="reads", kind="account_get",
        describe="pre-write health check -- object/type/id/name/created_at/groups/"
                  "connection_params + sources[].status (v1 has NO top-level status or is_locked)",
        fixture="account_get.json", target=None,
    ))

    n_profiles = min(len(recipients), budgets.cap.get("profile", 6))
    for i, letter in zip(range(n_profiles), _letters(n_profiles)):
        r = recipients[i]
        calls.append(PlannedCall(
            id=f"read:profile:{i + 1}", stage="reads", kind="profile",
            describe=f"provider_id, network_distance, first_name for {r.label} ({r.role}) -- "
                      "the ONLY place a write's provider_id is ever learned",
            fixture=f"profile_recipient_{letter}.json", target=r.public_identifier,
        ))

    calls.append(PlannedCall(
        id="read:relations:before", stage="reads", kind="relations",
        describe="baseline before the writes -- v1 items are FLAT (member_id/member_urn/"
                  "public_identifier), never nested under a `user` object",
        fixture="relations_page.json", target=None,
    ))
    calls.append(PlannedCall(
        id="read:relation_requests:before", stage="reads", kind="relation_requests",
        describe="the sent list BEFORE the writes -- Q7: does the live InvitationList carry a "
                  "`cursor`? (the v1 reference documents one; this is the observation)",
        fixture="invitations_sent_page.json", target=None,
    ))
    calls.append(PlannedCall(
        id="read:chats:1", stage="reads", kind="chats",
        describe="the chat list -- note this route does NOT validate account_id (a bogus id "
                  "still 200s empty), which is why the seat is proved via /accounts/{id}",
        fixture="chats_list.json", target=None,
    ))
    calls.append(PlannedCall(
        id="read:chat_messages:1", stage="reads", kind="chat_messages",
        describe="messages of the first chat, if one exists (no account_id on this route)",
        fixture="chat_messages_page.json", target=None,
    ))
    calls.append(PlannedCall(
        id="read:webhooks:1", stage="reads", kind="webhooks",
        describe="webhook REGISTRATION list -- the v1 substitute for the v2-only "
                  "GET /webhooks/conversations/ delivery log, which has no v1 equivalent "
                  "(see extra.route_substitutions in this run's report)",
        fixture="webhooks_list.json", target=None,
    ))

    # ---- WRITES -----------------------------------------------------------
    accept = tuple(r for r in recipients if r.role == "accept")
    withdraw_only = next((r for r in recipients if r.role == "withdraw_only"), None)

    n_invites = budgets.cap.get("invitation", 2)
    invite_slots = (("note", allowlist.PROBE_NOTE_TEXT, "invite_ok_with_note.json"),
                    ("no_note", None, "invite_ok_no_note.json"))
    for i in range(min(n_invites, len(invite_slots))):
        slot_name, note_text, fixture = invite_slots[i]
        r = accept[i] if i < len(accept) else None
        calls.append(PlannedCall(
            id=f"write:invitation:{slot_name}", stage="writes", kind="invitation",
            describe=(
                f"invitation {'WITH a note' if note_text else 'WITHOUT a note'} to "
                f"{r.label if r else '<no accept-cohort recipient named>'}"
            ),
            fixture=fixture, target=r.public_identifier if r else None,
        ))

    calls.append(PlannedCall(
        id="read:relation_requests:after", stage="reads", kind="relation_requests",
        describe="the sent list AGAIN -- do the two invitations above appear in it?",
        fixture="invitations_sent_page_after.json", target=None,
    ))

    n_withdrawals = budgets.cap.get("withdrawal", 1)
    for _ in range(n_withdrawals):
        calls.append(PlannedCall(
            id="write:withdrawal:1", stage="writes", kind="withdrawal",
            describe=(
                f"cancel a pending invitation to {withdraw_only.label}"
                if withdraw_only else
                "cancel a pending invitation -- NO role=withdraw_only recipient named"
            ),
            fixture="withdrawal_ok.json",
            target=withdraw_only.public_identifier if withdraw_only else None,
        ))

    n_messages = budgets.cap.get("message", 2)
    message_slots = ("start_chat", "send")
    for i in range(min(n_messages, len(message_slots))):
        slot_name = message_slots[i]
        r = accept[0] if accept else None
        if slot_name == "start_chat":
            describe = (
                f"start a chat with {r.label}" if r
                else "start a chat -- NO accept-cohort recipient named"
            )
            fixture = "start_chat_ok.json"
        else:
            describe = (
                f"send into the chat start-chat just created, to {r.label}" if r
                else "send into the chat start-chat just created -- NO accept-cohort recipient named"
            )
            fixture = "send_message_ok.json"
        calls.append(PlannedCall(
            id=f"write:message:{slot_name}", stage="writes", kind="message",
            describe=describe, fixture=fixture,
            target=r.public_identifier if r else None,
        ))

    calls.append(PlannedCall(
        id="read:account:2", stage="reads", kind="account_get",
        describe="post-write health re-check (same shape as read:account:1)",
        fixture="account_get_after.json", target=None,
    ))

    return calls


# ---------------------------------------------------------------------------
# Response classification -> the probe's own closed vocabulary (reasons.py).
# ---------------------------------------------------------------------------

# Kind -> the body key whose presence means "this write's response says it
# landed" (PRD §10.2 WPU3b's stop-code mapping: "a 2xx write whose body does
# not say whether it landed -> probe:indeterminate"). `withdraw` has no
# documented confirmation field on any surface this package has ever seen a
# response for, so it falls through to the generic "any parseable body on a
# 2xx counts" rule in `_classify_write` below rather than naming a key that
# would be a guess.
_WRITE_CONFIRM_KEY = {
    "write:invitation:note": "invitation_id",
    "write:invitation:no_note": "invitation_id",
    "write:message:start_chat": "chat_id",
    "write:message:send": "message_id",
}


def _safe_error_snippet(resp: transport.Response, secrets: tuple[str, ...]) -> str:
    """A stop `detail` string safe to write into a committed run report.

    **Review fix, 2026-09-18** ("raw Unipile response text bypasses the
    sanitiser into committed run reports"): `Stop.detail` reaches the same
    git history as a pinned fixture (`extra.calls[].detail`), so it gets
    the same sanitise-before-write rule a fixture gets — never
    `resp.text` (or `resp.body`) verbatim. `resp.body` is JSON already
    parsed into a dict/list, so it can be walked key-by-key exactly like a
    fixture body (`sanitise.sanitise`); an UNPARSEABLE body (`resp.body is
    None`) has no keys for that walk to find, so nothing about it beyond
    its length is safe to assume clean, and nothing more is included.
    """
    if resp.body is None:
        return f"(body did not parse as JSON, {len(resp.text)} raw char(s) — not included; see sanitise.py)"
    sanitised = sanitise.sanitise(resp.body, secrets=secrets)
    return json.dumps(sanitised, sort_keys=True)[:300]


def _classify_read(call: PlannedCall, resp: transport.Response,
                    secrets: tuple[str, ...]) -> tuple[str | None, str]:
    """`(stop_reason_or_None, detail)`. `None` means the read passed."""
    if resp.status == 0:
        return "probe:network_error", resp.error or "no HTTP response"
    if resp.status == 404:
        # Every row in this plan now names a route verified against Unipile's
        # own v1 reference (`http.py`'s per-builder docstrings), so a 404 is
        # unambiguously a route-shape mismatch -- there is no longer any row
        # whose 404 is an expected missing precondition. The one that used to
        # be (`GET /webhooks/conversations/`, which needed an `endpoint_id`
        # nothing here creates) was a v2-only route and has been replaced by
        # `GET /api/v1/webhooks`; see `http.route_webhooks_list`.
        return "probe:route_not_found", f"404 on {call.id}, a route this plan expects to exist"
    if 200 <= resp.status < 300:
        return None, ""
    return "probe:api_error", f"HTTP {resp.status}: {_safe_error_snippet(resp, secrets)}"


def _signals_abandon(resp: transport.Response) -> str | None:
    if resp.status == 429:
        return "429"
    if isinstance(resp.body, dict):
        haystack = str(resp.body).lower()
        for marker in _ABANDON_SIGNAL_MARKERS:
            if marker in haystack:
                return marker
    return None


def _classify_write(call: PlannedCall, resp: transport.Response,
                     secrets: tuple[str, ...]) -> tuple[str | None, str]:
    if resp.status == 0:
        return "probe:network_error", resp.error or "no HTTP response"
    if resp.status == 404:
        return "probe:route_not_found", f"404 on {call.id}, a route this plan expects to exist"
    if not (200 <= resp.status < 300):
        return "probe:api_error", f"HTTP {resp.status}: {_safe_error_snippet(resp, secrets)}"
    confirm_key = _WRITE_CONFIRM_KEY.get(call.id)
    if confirm_key is not None:
        if isinstance(resp.body, dict) and confirm_key in resp.body:
            return None, ""
        return "probe:indeterminate", (
            f"HTTP {resp.status} but the body carries no `{confirm_key}` -- "
            "cannot tell whether this landed; charged, never retried"
        )
    # Withdrawal: no documented confirmation field anywhere. Any parseable
    # 2xx body counts as a pass; a genuinely empty/unparseable body is the
    # same "does not say whether it landed" case as a missing confirm key.
    if resp.body is not None:
        return None, ""
    return "probe:indeterminate", f"HTTP {resp.status} with an empty/unparseable body"


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def _error_fixture_name(base_fixture: str, status: int) -> str:
    """`call.fixture`'s own name, with the REAL observed HTTP status folded
    in, so a non-2xx pin can never collide with (or silently overwrite)
    that same call's happy-path fixture. A name that already encodes this
    exact status (`webhook_conversations_404.json`, `build_plan`'s own name
    for the one already-expected 404) is left exactly alone — appending
    `_404` to a name that already says 404 would be noise, not signal."""
    stem = base_fixture[:-5] if base_fixture.endswith(".json") else base_fixture
    marker = str(status)
    if marker in stem:
        return base_fixture
    return f"{stem}_{marker}.json"


def _pin_fixture(fixtures_stage, call: "PlannedCall", fixture_name: str,
                  method: str, path: str, resp: transport.Response,
                  api_key: str) -> None:
    """Sanitise -> scan -> write, for ANY real response — a 2xx pass or a
    real non-2xx/indeterminate stop alike (see `_pin_error_fixture` below
    for why the latter matters). Owns the fixtures-stage arrive/pass/stop
    triad for `call.id` so both call sites (the pass path and the error
    path in `run()`) share one accounting rule rather than two that could
    drift apart."""
    fixtures_stage.arrive(call.id)
    try:
        secrets = tuple(s for s in (api_key,) if s)
        path_written = sanitise.write_fixture(
            fixture_name,
            call=f"{method} {path}",
            status=resp.status,
            headers=resp.headers,
            body=resp.body,
            note=call.describe,
            secrets=secrets,
            directory=FIXTURES_DIR,
        )
    except sanitise.SanitiserError as exc:
        fixtures_stage.stop(call.id, "probe:sanitiser_refused", str(exc))
        return
    except OSError as exc:
        fixtures_stage.stop(call.id, "probe:write_failed", str(exc))
        return
    fixtures_stage.pass_on(call.id)
    # `probe:redacted` (reasons.py FLAGS): read the fixture back rather than
    # re-deriving sanitise()'s own redaction log a second time — one source
    # of truth (the file just written) for whether anything was actually
    # changed, never a second, possibly-diverging sanitise() call.
    try:
        written = json.loads(path_written.read_text())
        if written.get("_redactions"):
            fixtures_stage.flag(call.id, "probe:redacted",
                                 f"{len(written['_redactions'])} value(s) redacted in {fixture_name}")
    except (OSError, ValueError):
        pass


def _pin_error_fixture(fixtures_stage, call: "PlannedCall", resp: transport.Response,
                        method: str, path: str, api_key: str) -> None:
    """**Review fix, 2026-09-18** ("non-2xx responses are never pinned, so
    the real error taxonomy can never be diffed"): a call that classifies
    to a stop reason used to skip fixture-writing entirely (`continue`
    before `fixtures_stage.arrive`/`sanitise.write_fixture` ever ran) — so
    a fixture was only ever written for a 2xx. PRD §10.2 WPU3b's own
    acceptance line asks to "capture the first real 422 ... and pin it in
    a fixture before either reading is trusted" (§11.2 Q2), and WPU3's
    inferred taxonomy this package exists to check reality against is
    overwhelmingly error shapes (36 files) — discarding a real 422/429/5xx
    body into a 300-character stop-detail string left nothing to diff.

    `resp.status == 0` (`probe:network_error` — a network failure with no
    HTTP response at all: DNS, TLS, a socket timeout) is the one stop with
    nothing real to sanitise or pin, so it is the only one skipped here.
    Every other stop still had a real response and gets one, named via
    `_error_fixture_name` so it never collides with that call's own
    happy-path fixture name.
    """
    if resp.status == 0:
        return
    fixture_name = _error_fixture_name(call.fixture, resp.status)
    _pin_fixture(fixtures_stage, call, fixture_name, method, path, resp, api_key)


def _issue(client: transport.ProbeClient, route: tuple) -> transport.Response:
    method, path, query, body = route
    return client.call(method, path, query=query, body=body)


def _route_for(client: transport.ProbeClient, call: PlannedCall,
                context: dict) -> tuple | None:
    """Builds the (method, path, query, body) tuple for one PlannedCall,
    given whatever the run has resolved so far in `context`. Returns None
    when a required runtime fact (a chat id, a request id to withdraw) is
    missing -- the caller turns that into `probe:precondition_missing`.
    """
    if call.id == "read:accounts:1":
        return transport.route_accounts_list()
    if call.id in ("read:account:1", "read:account:2"):
        account_id = context.get("account_id")
        return transport.route_account_get(account_id) if account_id else None
    if call.id.startswith("read:profile:"):
        return client.route_profile(call.target) if call.target else None
    if call.id == "read:relations:before":
        return client.route_relations()
    if call.id in ("read:relation_requests:before", "read:relation_requests:after"):
        return client.route_invitations_sent()
    if call.id == "read:chats:1":
        return client.route_chats()
    if call.id == "read:chat_messages:1":
        chat_id = context.get("first_chat_id")
        return client.route_chat_messages(chat_id) if chat_id else None
    if call.id == "read:webhooks:1":
        return transport.route_webhooks_list()
    if call.id in ("write:invitation:note", "write:invitation:no_note"):
        if not call.target:
            return None
        provider_id = _provider_id_for(context, call.target)
        if not provider_id:
            return None
        note = allowlist.PROBE_NOTE_TEXT if call.id.endswith(":note") else None
        return client.route_send_invitation(provider_id, note)
    if call.id == "write:withdrawal:1":
        invitation_id = context.get("withdrawable_invitation_id")
        return client.route_withdraw_invitation(invitation_id) if invitation_id else None
    if call.id == "write:message:start_chat":
        target = _message_target(context, call)
        if not target:
            return None
        provider_id = _provider_id_for(context, target)
        if not provider_id:
            return None
        return client.route_start_chat(provider_id, allowlist.PROBE_MESSAGE_TEXT)
    if call.id == "write:message:send":
        chat_id = context.get("message_chat_id")
        return client.route_send_message(chat_id, allowlist.PROBE_MESSAGE_TEXT) if chat_id else None
    raise AssertionError(f"no route builder for {call.id!r}")


def _provider_id_for(context: dict, public_identifier: str) -> str | None:
    """Looks up the ACo…/ADo… provider id a `read:profile:*` row resolved
    for this recipient this run (`context["provider_ids"][public_identifier]`,
    set by `_capture_runtime_state`). Unipile v1's `POST /api/v1/users/invite`
    documents `provider_id` as "the id of the user to add. It has to be the
    provider's id", and `POST /api/v1/chats` takes `attendees_ids` of the
    same shape -- never a public identifier or a profile URL. So a write
    whose recipient has no resolved provider id yet must stop
    `probe:precondition_missing`, never fall back to sending the public
    identifier.
    """
    return context.get("provider_ids", {}).get(public_identifier)


FIRST_DEGREE = "FIRST_DEGREE"


def _message_target(context: dict, call: PlannedCall) -> str | None:
    """The recipient the message step actually writes to: the planned target
    if this run's profile fetch showed it first degree, else the first
    accept-cohort recipient that is, else None (→ `probe:precondition_missing`).
    The plan names `accept[0]` before anything is known; the accepts land in
    whatever order Luka and Iyad click, and a start-chat to a 2nd-degree
    recipient is a refused 422 that spends a message slot for nothing
    (run 30). Only recipients on the allow-list with role "accept" are ever
    considered, and only when THIS run's profile read said first degree --
    never a remembered or assumed relationship."""
    if context.get("plan"):
        return call.target  # plan mode prints the planned target's route; no distance is known yet
    distances = context.get("network_distance", {})
    candidates = []
    if call.target:
        candidates.append(call.target)
    candidates += [r.public_identifier for r in allowlist.accept_cohort()
                   if r.public_identifier not in candidates]
    for ident in candidates:
        if distances.get(ident) == FIRST_DEGREE and _provider_id_for(context, ident):
            context.setdefault("message_target", {})[call.id] = ident
            return ident
    return None


def _precondition_detail(call: PlannedCall, context: dict) -> str:
    if call.id in ("read:account:1", "read:account:2"):
        return "no account_id resolved yet (the seat read never produced one)"
    if call.id.startswith("read:profile:"):
        return "no target -- RECIPIENTS is empty (see allowlist.py's own open issue)"
    if call.id == "read:chat_messages:1":
        return "no existing chat -- GET /chats returned none"
    if call.id in ("write:invitation:note", "write:invitation:no_note"):
        if not call.target:
            return "no accept-cohort recipient named -- RECIPIENTS is empty; Luka has not named the controlled recipient accounts"
        return (
            f"{call.target} is named but no provider_id was resolved for it yet -- "
            "its read:profile:* row has not passed this run, and Unipile's write routes "
            "require the ACo…/ADo… provider id, never the public identifier"
        )
    if call.id == "read:webhooks:1":
        return "no webhook list could be read (GET /api/v1/webhooks is org-level and needs no id)"
    if call.id == "write:withdrawal:1":
        withdraw_only = next((r for r in allowlist.RECIPIENTS if r.role == "withdraw_only"), None)
        if withdraw_only is None:
            return (
                "no recipient with role='withdraw_only' is named -- withdrawing "
                "either controlled invitation costs a first accept and locks "
                "re-invitation for ~3 weeks, so this probe never substitutes an "
                "accept-cohort recipient for the withdrawal"
            )
        return (
            f"{withdraw_only.label} is named as role='withdraw_only', but "
            "read:relation_requests:before found no pending sent invitation to that "
            "recipient this run -- there is nothing of ours on record to cancel yet"
        )
    if call.id == "write:message:start_chat":
        if not call.target:
            return "no accept-cohort recipient named, or the named recipient is not yet a 1st-degree connection"
        distances = context.get("network_distance", {})
        if distances and not any(distances.get(r.public_identifier) == FIRST_DEGREE
                                 for r in allowlist.accept_cohort()):
            shown = ", ".join(f"{k}={v}" for k, v in sorted(distances.items()))
            return (f"no accept-cohort recipient is first degree yet on this run's profile reads "
                    f"({shown}) -- the accepts have not landed; start-chat to a 2nd-degree "
                    f"recipient is a refused 422 (run 30), so nothing is sent")
        return (
            f"{call.target} is named but no provider_id was resolved for it yet -- "
            "its read:profile:* row has not passed this run, and Unipile's write routes "
            "require the ACo…/ADo… provider id, never the public identifier"
        )
    if call.id == "write:message:send":
        if call.target is None:
            # Shares message:start_chat's target (build_plan) -- with no
            # accept-cohort recipient named there is nobody to message at
            # all, independent of whether a chat would ever exist.
            return ("no accept-cohort recipient named -- RECIPIENTS is empty; "
                    "message:send shares message:start_chat's target")
        return "no chat exists from write:message:start_chat this run to send into"
    del context
    return "a required precondition is missing"


def run(*, apply: bool, reads_only: bool, seat: str | None, label: str,
        write_report_flag: bool) -> int:
    started = now_iso()
    # One run, one registry: provider ids resolved by a PREVIOUS invocation in
    # this process (only ever a test, since a real run is one process) must
    # never be treated as resolved by this one. `sanitise.py` reads this
    # registry to decide whether an id in a fixture is ours, and "ours" has to
    # mean "this run's own profile fetch said so".
    allowlist.reset_resolved_provider_ids()
    budgets = allowlist.Budgets.from_runs(RUNS_DIR)
    recipients = allowlist.RECIPIENTS
    plan = build_plan(budgets, account_id=None, recipients=recipients)

    ledger = Ledger("linkedin", vocabulary=reasons.REASONS, flag_vocabulary=reasons.FLAGS)
    reads = ledger.stage("reads")
    writes = ledger.stage("writes")
    fixtures_stage = ledger.stage("fixtures", input="reads/writes")
    # "taxonomy" is registered by `_finish`, the only place that actually
    # populates it (every real-fixture Expectation, diffed against the
    # inferred one) -- registering it here too would just be a second,
    # redundant `ledger.stage()` call for the same name.

    routes = plan_routes(plan)

    if not apply:
        print("--plan (dry run, default) -- issuing ZERO calls.")
        print(f"Base URL: $UNIPILE_DSN + {transport.API_PREFIX}  (Unipile v1; the account id "
              "is a query param on GET/DELETE and a body field on POST, never a path segment)")
        print(f"Placeholders resolved at run time: {PLAN_ACCOUNT_ID} (from GET /accounts), "
              f"{PLAN_PROVIDER_ID} (from each recipient's own profile fetch), "
              f"{PLAN_CHAT_ID}, {PLAN_INVITATION_ID}")
        for call in plan:
            stage = reads if call.stage == "reads" else writes
            stage.arrive(call.id)
            stage.stop(call.id, "probe:dry_run")
            route = routes.get(call.id)
            route_line = (transport.format_route(route) if route is not None
                          else "(route resolved at run time)")
            print(f"  [{call.stage:6}] {call.id:32} kind={call.kind:20} "
                  f"target={call.target or '-':40} fixture={call.fixture}\n"
                  f"           {route_line}\n"
                  f"           {call.describe}")
        for sub in ROUTE_SUBSTITUTIONS:
            print(f"  NOTE  {sub['row']}: planned {sub['planned']} -> issuing {sub['issued']}")
        return _finish(ledger, budgets, present={}, invite_ids={}, sent_after_ids=None,
                       started=started, label=label, write_report_flag=write_report_flag,
                       apply=False, account_body={}, seat_ok=None, routes=routes)

    if seat != allowlist.SEAT_LABEL:
        print(
            f"--apply requires --seat {allowlist.SEAT_LABEL!r} exactly "
            f"(matching allowlist.SEAT_LABEL); got {seat!r}. Refusing before any call.",
            file=sys.stderr,
        )
        return 2

    api_key = _env("UNIPILE_API_KEY")
    dsn = _env("UNIPILE_DSN")
    if not api_key or not dsn:
        print("UNIPILE_API_KEY and UNIPILE_DSN must be set (set -a && . ./.env && set +a).",
              file=sys.stderr)
        return 2

    client = transport.ProbeClient(dsn, api_key, account_id="", transport=transport.urllib_transport)
    context: dict = {}
    present: dict[str, dict] = {}
    invite_ids: dict[str, str] = {}
    sent_after_ids: list | None = None
    account_body: dict = {}
    seat_ok: bool | None = None
    abandon_reason: str | None = None

    for call in plan:
        stage = reads if call.stage == "reads" else writes
        stage.arrive(call.id)
        kind = call.kind
        is_write = call.stage == "writes"

        # Allow-list enforcement (U1's "WHAT may be called") runs first, for
        # every write, before reads_only/seat/abandon/budget and BEFORE any
        # network call: this is allowlist.py's own documented contract ("...
        # every write this probe attempts stops with probe:not_allowlisted
        # ... which is the correct, safe behaviour for an unset allow-list")
        # and the guardrail that every write target is enforced IN CODE, not
        # only by construction in build_plan. `call.target is None` covers
        # every write whose role (accept-cohort or withdraw_only) has no
        # named recipient at all -- message:send included, since it shares
        # message:start_chat's target and is equally unwriteable with no
        # recipient named. A target that IS resolved is still re-checked
        # against allowlist.RECIPIENTS directly (defense in depth against a
        # future build_plan bug that resolves a target off the allow-list).
        if is_write and call.target is None:
            stage.stop(call.id, "probe:not_allowlisted", _precondition_detail(call, context))
            continue

        if is_write and call.target is not None and not allowlist.is_allowed_recipient(call.target):
            stage.stop(call.id, "probe:not_allowlisted",
                       f"target {call.target!r} is not on allowlist.RECIPIENTS")
            continue

        if reads_only and is_write:
            stage.stop(call.id, "probe:dry_run")
            continue

        # Review fix, 2026-09-18 (round one finding: "the seat pin is only
        # enforced when the accounts read actually executes"): `seat_ok` is
        # set to `True` or `False` ONLY inside the `read:accounts:1` branch
        # below, and ONLY when that row actually runs its classification.
        # If that row stops for any OTHER reason first --
        # `probe:budget_exhausted`, `probe:network_error`, a non-2xx
        # `probe:api_error` -- `seat_ok` stays `None` forever, and
        # `client.account_id` stays the construction-time placeholder `""`
        # (never confirmed as the pinned throwaway).
        #
        # Review fix, 2026-09-18 (round two finding: "reads run against the
        # unverified placeholder account id when the seat read fails"): the
        # round-one fix above gated writes only (`is_write and seat_ok is
        # not True`), reasoning that an unresolved read "degrades to a
        # 404/precondition_missing on its own". That reasoning was wrong --
        # `unipile.ts` documents `/chats` as NOT validating `account_id` at
        # all (a bad or empty id still 200s with an empty list, see
        # `tools/linkedin/CLAUDE.md`'s "Live contract facts"), so an
        # unresolved read against `/api/v1//chats` reaches Unipile for
        # real, can 200, and gets pinned as a fixture under someone else's
        # (or nobody's) account id. There is no narrower-but-still-safe
        # gate for reads left to keep: every row but `read:accounts:1`
        # itself -- read or write -- now requires `seat_ok is True` before
        # its route is even built. Reads and writes keep their PRE-EXISTING
        # reason codes (`probe:not_allowlisted` for a write, matching
        # allowlist.py's own documented contract that every write this
        # probe attempts stops with that code; `probe:precondition_missing`
        # for a read, a missing runtime fact rather than a WHAT-may-be-
        # called refusal) -- only the CONDITION that gates a read changed,
        # from `seat_ok is False` (confirmed mismatch only) to `seat_ok is
        # not True` (mismatch OR never resolved, the same bar a write now
        # shares).
        if call.id != "read:accounts:1" and seat_ok is not True:
            if is_write:
                detail = (
                    "seat mismatch on the first read stopped every remaining write"
                    if seat_ok is False else
                    "the seat read (read:accounts:1) did not pass this run -- no write may "
                    "proceed against an unresolved/placeholder account id"
                )
                stage.stop(call.id, "probe:not_allowlisted", detail)
            else:
                detail = (
                    "seat mismatch on the first read stopped every remaining row"
                    if seat_ok is False else
                    "the seat read (read:accounts:1) did not pass this run -- no read may "
                    "proceed against an unresolved/placeholder account id (some routes, e.g. "
                    "/chats, do not validate account_id and would 200 against the wrong seat)"
                )
                stage.stop(call.id, "probe:precondition_missing", detail)
            continue

        if is_write and abandon_reason is not None:
            stage.stop(call.id, "probe:precondition_missing",
                       f"ABANDON RULE: a prior write answered with {abandon_reason!r}; "
                       "the probe does not keep going into a seat that is telling us to stop")
            continue

        if budgets.would_exceed(kind, 1):
            stage.stop(call.id, "probe:budget_exhausted",
                       f"{kind}: {budgets.spent.get(kind, 0)}/{budgets.cap[kind]} already spent "
                       "(prior wpu3b run reports included)")
            continue

        route = _route_for(client, call, context)
        if route is None:
            stage.stop(call.id, "probe:precondition_missing", _precondition_detail(call, context))
            continue

        budgets.charge(kind, 1)
        resp = _issue(client, route)

        if call.id == "read:accounts:1":
            items = resp.body.get("items") if isinstance(resp.body, dict) else None
            # Review fix, 2026-09-18 ("the seat pin only inspects items[0]
            # of GET /accounts"): the pinned throwaway is found by scanning
            # every item for its identifier, never assumed to be whichever
            # one Unipile happened to list first -- decisions.md 2026-09-18
            # 09:49 pins by identifier precisely because the workspace
            # holds more than one account.
            matched = allowlist.find_seat_account(items)
            if resp.status == 200 and matched is not None:
                try:
                    account_id = allowlist.assert_seat(matched)
                    context["account_id"] = account_id
                    # Every account-SCOPED route builder (route_profile,
                    # route_relations, route_chats, the write routes, ...)
                    # reads `self.account_id` off the client, not off
                    # `context` -- it has to be set here, the moment the
                    # real id is known, or every later route in this run
                    # would still be built against the placeholder "" this
                    # client was constructed with.
                    client.account_id = account_id
                    seat_ok = True
                except allowlist.SeatMismatch as exc:
                    # Defensive only: find_seat_account already matched on
                    # the same identifier assert_seat checks, so this is
                    # reachable only if the matched item is missing a
                    # usable account id.
                    seat_ok = False
                    stage.stop(call.id, "probe:precondition_missing", str(exc))
                    continue
            elif resp.status == 200:
                seat_ok = False
                n = len(items) if isinstance(items, list) else 0
                stage.stop(call.id, "probe:precondition_missing",
                           f"GET /accounts returned {n} account(s), none matching the pinned "
                           f"throwaway {allowlist.SEAT_PUBLIC_IDENTIFIER!r} -- either the seat "
                           "is not connected, or it is connected under a different identifier")
                continue

        method, path = route[0], route[1]
        secrets = tuple(s for s in (api_key,) if s)
        reason, detail = (_classify_read(call, resp, secrets) if not is_write
                           else _classify_write(call, resp, secrets))
        if reason is not None:
            stage.stop(call.id, reason, detail)
            # Review fix, 2026-09-18 (finding: "the abandon signal is only
            # inspected on write responses"): `_signals_abandon` reads a
            # 429 or a checkpoint/restriction marker off ANY response body
            # -- nothing about it is write-specific, and a seat that is
            # about to be checkpointed can show that signal on a READ just
            # as easily (a rate-limited `GET /accounts` or `GET /relations`
            # answering 429, say). Gating this to `is_write` meant a run
            # could see the seat telling it to stop on a read and keep
            # sending writes anyway. The ABANDON RULE's *consequence* stays
            # write-only (`if is_write and abandon_reason is not None:`,
            # above) -- reads are cheap and safe to keep issuing even once
            # abandon fires; only the *signal detection* was too narrow.
            signal = _signals_abandon(resp)
            if signal is not None:
                abandon_reason = signal
            _pin_error_fixture(fixtures_stage, call, resp, method, path, api_key)
            continue

        stage.pass_on(call.id)
        _capture_runtime_state(call, resp, context, invite_ids)
        if call.id == "read:relation_requests:after":
            sent_after_ids = _extract_sent_ids(resp)
        signal = _signals_abandon(resp)
        if signal is not None:
            abandon_reason = signal
        if is_write:
            if call.id in ("write:invitation:note", "write:invitation:no_note"):
                # Q5 (PRD §11.2): does the invite response carry a `usage`
                # quota signal? Flagged here, on the actual passing row,
                # rather than only reported in prose by `_answer_q5` --
                # `Stage.flag()` was otherwise dead code for this signal
                # (review finding 2026-09-18).
                if isinstance(resp.body, dict) and "usage" in resp.body:
                    writes.flag(call.id, "probe:usage_percent_present",
                                f"usage={resp.body['usage']!r}")
                else:
                    writes.flag(call.id, "probe:usage_percent_absent",
                                "no `usage` field on this invite response")

        _pin_fixture(fixtures_stage, call, call.fixture, method, path, resp, api_key)

        exp_key = _TAXONOMY_KEY.get(call.id)
        if exp_key is not None:
            # Sanitised, never the raw response, before it can reach
            # `present` -- `present` feeds `taxonomy.run_taxonomy`'s Diffs
            # and `_answer_q10`'s raw header dump straight into the
            # committed run report's `extra.contract_diffs`/`extra.answers`
            # (review finding 2026-09-18, "raw Unipile response text
            # bypasses the sanitiser"). Sanitising here does not corrupt the
            # diff: `sanitise()` only ever replaces a value at a secret/PII/
            # free-text KEY with a `<redacted:...>`/`<ours:...>` STRING
            # token, never touches a key's own name or a number/bool/None,
            # so `paths_of`'s type-based comparison and the vocabulary/
            # status checks in `diff_fixture` see the same shape either way.
            present[exp_key] = {
                "status": resp.status,
                "headers": sanitise.sanitise(resp.headers, secrets=secrets),
                "body": sanitise.sanitise(resp.body, secrets=secrets),
            }

        if call.id == "read:account:1":
            account_body = resp.body if isinstance(resp.body, dict) else {}

    return _finish(ledger, budgets, present=present, invite_ids=invite_ids,
                   sent_after_ids=sent_after_ids, started=started, label=label,
                   write_report_flag=write_report_flag, apply=True,
                   account_body=account_body, seat_ok=seat_ok, routes=routes, context=context)


# One real fixture per taxonomy Expectation.key this probe can pin -- kept
# separate from `_WRITE_CONFIRM_KEY` because it maps call id -> taxonomy key,
# not call id -> a body field.
_TAXONOMY_KEY = {
    "read:accounts:1": "accounts_list",
    "read:account:1": "account_get",
    "read:profile:1": "profile",
    "read:relations:before": "relations",
    "read:relation_requests:before": "invites_sent",
    "read:chats:1": "chats",
    "read:chat_messages:1": "chat_messages",
    "read:webhooks:1": "webhooks",
    "write:invitation:note": "invite_ok",
    "write:message:start_chat": "start_chat",
    "write:message:send": "send_message",
}


def _capture_runtime_state(call: PlannedCall, resp: transport.Response,
                            context: dict, invite_ids: dict) -> None:
    body = resp.body
    if call.id == "read:chats:1" and isinstance(body, dict):
        items = body.get("items")
        if isinstance(items, list) and items and isinstance(items[0], dict):
            context["first_chat_id"] = items[0].get("id")
    if call.id.startswith("read:profile:") and isinstance(body, dict) and call.target:
        # Review fix (finding: "invitations and start-chat sent with the
        # public identifier where Unipile requires the provider id"): the
        # profile fetch is the ONLY place this probe ever learns a
        # recipient's ACo…/ADo… provider id -- capture it here, keyed by
        # the public_identifier the allow-list and PlannedCall.target both
        # use, so `_provider_id_for` can resolve it at write time. Never
        # written onto `allowlist.Recipient` itself: that dataclass is
        # frozen and `RECIPIENTS` is a shared module constant, so mutating
        # it would leak one run's resolved id into every later run.
        # Also keep the distance LinkedIn reports for this recipient, so the
        # message step can pick a recipient who is ALREADY first degree
        # (run 30: `POST /chats` to a 2nd-degree recipient is a 422, and the
        # accepts arrive at their own pace). Keyed the same way.
        context.setdefault("network_distance", {})[call.target] = body.get("network_distance")
        provider_id = body.get("provider_id")
        if provider_id:
            context.setdefault("provider_ids", {})[call.target] = provider_id
            # Also told to `allowlist`, so `sanitise.py` knows this id is OURS
            # and writes it into a fixture as `<ours:{label}>` rather than
            # anonymising one of our own two recipients as a stranger. That
            # registry is per-process run state, never a mutation of the
            # frozen RECIPIENTS rows -- see allowlist.RESOLVED_PROVIDER_IDS.
            allowlist.note_resolved_provider_id(call.target, provider_id)
    if call.id == "read:relation_requests:before" and isinstance(body, dict):
        # Review fix (finding: "the withdrawal write can never execute --
        # nothing ever resolves a request id"): the withdraw_only recipient
        # is never invited BY THIS PROBE (round two F10 -- withdrawing an
        # accept-cohort invitation costs a first accept), so the request id
        # this probe's one withdrawal cancels can only be one already pending
        # against that recipient, found here in the BEFORE read of the sent
        # list.
        #
        # **v1 shape, 2026-09-18.** `InvitationSent` is FLAT: the recipient's
        # public slug is `invited_user_public_id` directly on the item, NOT
        # `user.public_identifier` (the v2 shape this used to read, on a
        # route that 404s live). Matched on that, never guessed, never
        # assumed present.
        withdraw_only = next((r for r in allowlist.RECIPIENTS if r.role == "withdraw_only"), None)
        items = body.get("items")
        if withdraw_only is not None and isinstance(items, list):
            for item in items:
                if not isinstance(item, dict):
                    continue
                if item.get("invited_user_public_id") == withdraw_only.public_identifier:
                    invitation_id = item.get("id")
                    if invitation_id:
                        context["withdrawable_invitation_id"] = invitation_id
                    break
    if call.id in ("write:invitation:note", "write:invitation:no_note") and isinstance(body, dict):
        inv_id = body.get("invitation_id")
        if inv_id:
            invite_ids[call.id] = inv_id
    if call.id == "write:message:start_chat" and isinstance(body, dict):
        chat_id = body.get("chat_id")
        if chat_id:
            context["message_chat_id"] = chat_id


def _extract_sent_ids(resp: transport.Response) -> list:
    if isinstance(resp.body, dict) and isinstance(resp.body.get("items"), list):
        return [item.get("id") for item in resp.body["items"] if isinstance(item, dict)]
    return []


def _env(name: str) -> str:
    import os
    return os.environ.get(name, "")


def _record_taxonomy_ledger(ledger: Ledger, diffs: list, missing_keys: list[str]) -> None:
    """**Review fix, 2026-09-18** ("the taxonomy stage never stops a row,
    so its two reason codes are dead and missing fixtures are only a
    tally"): the old code `arrive()`d and immediately `pass_on()`d every
    taxonomy row at CAPTURE time, before `taxonomy.run_taxonomy` had even
    run — so a row whose real shape violated a `must_have` path (a
    `blocker` Diff) was recorded `passed`, and a key with no real fixture
    pinned this run only showed up in the free-text `extra.
    taxonomy_missing_keys` list, never as a ledger row at all. That broke
    `tools/CLAUDE.md`'s law for the one stage whose whole job is recording
    disagreements: "the stopped row keeps its id and reason in the run
    report, never only a tally."

    Runs once, in `_finish`, after `run_taxonomy` has already produced its
    real answer — one row per `taxonomy.Expectation` that has a real
    fixture to check at all (`exp.real` non-empty; `rate_limits` is the one
    exception, and it is skipped by `run_taxonomy` itself for the same
    reason, see that module's own docstring), keyed by `Expectation.key`
    (stable regardless of which call id happened to feed it):

    - a key in `missing_keys` (no real fixture pinned this run, whether
      because RECIPIENTS was empty, the budget was exhausted, or a prior
      stage stopped it) stops `probe:no_real_fixture`;
    - a key with at least one `severity == "blocker"` Diff stops
      `probe:shape_mismatch` — the real shape violates something the
      engine reads unconditionally;
    - anything else passes, and is flagged `probe:shape_confirmed` when it
      has literally zero diffs (a perfect match) or `probe:contract_diff`
      when it has only non-blocking ones (major/minor/informational) —
      reviving `Stage.flag()`, otherwise entirely dead code in this
      package.
    """
    taxonomy_stage = ledger.stage("taxonomy", input="fixtures")
    diffs_by_key: dict[str, list] = {}
    for d in diffs:
        diffs_by_key.setdefault(d.key, []).append(d)
    missing = set(missing_keys)

    for exp in taxonomy.EXPECTATIONS:
        if not exp.real:
            continue  # e.g. rate_limits -- no single fixture, nothing to arrive here.
        key = exp.key
        taxonomy_stage.arrive(key)
        if key in missing:
            taxonomy_stage.stop(key, "probe:no_real_fixture",
                                 f"no real fixture is pinned for {key!r} this run -- "
                                 "nothing to diff against WPU3's inferred fixture")
            continue
        key_diffs = diffs_by_key.get(key, [])
        blockers = [d for d in key_diffs if d.severity == "blocker"]
        if blockers:
            summary = "; ".join(f"{d.kind}@{d.path}" for d in blockers)
            taxonomy_stage.stop(key, "probe:shape_mismatch",
                                 f"{len(blockers)} blocker diff(s) against the inferred fixture: {summary}")
        else:
            taxonomy_stage.pass_on(key)
        if key_diffs:
            taxonomy_stage.flag(key, "probe:contract_diff",
                                 f"{len(key_diffs)} diff(s) recorded, see extra.contract_diffs")
        else:
            taxonomy_stage.flag(key, "probe:shape_confirmed",
                                 "the real fixture matches the inferred one on every checked path")


def _finish(ledger: Ledger, budgets: allowlist.Budgets, *, present: dict, invite_ids: dict,
            sent_after_ids, started: str, label: str, write_report_flag: bool, apply: bool,
            account_body: dict, seat_ok: bool | None, routes: dict | None = None,
            context: dict | None = None) -> int:
    # The rows this invocation enumerated, in plan order -- rebuilt here from
    # the same `build_plan` the caller used rather than threaded through, so
    # `route_table` can never list a row the plan does not contain.
    plan_rows = build_plan(budgets, account_id=None, recipients=allowlist.RECIPIENTS)
    diffs, missing_keys = taxonomy.run_taxonomy(present)
    diffs_sorted = sorted(diffs, key=lambda d: {"blocker": 0, "major": 1, "minor": 2,
                                                 "informational": 3}.get(d.severity, 4))
    answers = taxonomy.answers(diffs, present)
    _record_taxonomy_ledger(ledger, diffs, missing_keys)

    accept_cohort = tuple(r for r in allowlist.RECIPIENTS if r.role == "accept")

    if sent_after_ids is None:
        sent_shows: object = "unknown"
        sent_detail = "the AGAIN read (read:relation_requests:after) did not run this invocation"
    elif not invite_ids:
        sent_shows = "unknown"
        sent_detail = "no invitation was sent this run to look for"
    else:
        sent_shows = all(inv_id in sent_after_ids for inv_id in invite_ids.values())
        sent_detail = f"checked {list(invite_ids.values())} against {sent_after_ids}"

    metadata = account_body.get("metadata") if isinstance(account_body, dict) else None
    connection_params = account_body.get("connection_params") if isinstance(account_body, dict) else None
    im = connection_params.get("im") if isinstance(connection_params, dict) else None
    n_invitations_this_run = len(invite_ids)

    extra = {
        "seat": {
            "label": allowlist.SEAT_LABEL,
            "public_identifier": allowlist.SEAT_PUBLIC_IDENTIFIER,
            "account_id": account_body.get("id"),
            "sources_status": (im.get("connection_method") if isinstance(im, dict) else None),
            "seat_matched": seat_ok,
            "metadata_products_connection_status": (
                metadata.get("products_connection_status") if isinstance(metadata, dict) else None
            ),
        },
        "allowlist": [
            {"label": r.label, "public_identifier": r.public_identifier,
             "owner": r.owner, "role": r.role}
            for r in allowlist.RECIPIENTS
        ],
        "message_target": (context or {}).get("message_target", {}),
        "network_distance": (context or {}).get("network_distance", {}),
        "detection_lag_gate": {
            "controlled_recipients": len(accept_cohort),
            "first_accepts_available": len(accept_cohort),
            "note": (
                "Two owned accounts supply two first accepts, not six (round two F10): "
                "one first accept per named controlled recipient. RECIPIENTS is currently "
                "empty (allowlist.py's own open issue), so this run's denominator is 0 and "
                "stage 1 cannot yet claim a single controlled accept."
                if not accept_cohort else
                f"{len(accept_cohort)} named accept-cohort recipient(s) supply "
                f"{len(accept_cohort)} first accept(s), not more."
            ),
        },
        "budgets": budgets.to_dict(),
        # The exact v1 route table this invocation planned, so a reader of
        # the report never has to reconstruct it from the code that produced
        # it. Placeholders (ACCOUNT_ID, PROVIDER_ID, CHAT_ID, INVITATION_ID)
        # mark the ids a live run resolves as it goes.
        "route_table": [
            {"id": call.id, "kind": call.kind,
             "route": (transport.format_route(routes[call.id]) if routes and call.id in routes
                        else "(route resolved at run time)")}
            for call in plan_rows
        ],
        "route_substitutions": [dict(sub) for sub in ROUTE_SUBSTITUTIONS],
        "calls": [],  # filled below, after we know the ledger's own stop/pass split
        "sent_list_shows_probe_invitations": sent_shows,
        "sent_list_shows_probe_invitations_detail": sent_detail,
        "sent_list_fixture": "invitations_sent_page_after.json",
        "contract_diffs": [d.to_dict() for d in diffs_sorted],
        "taxonomy_missing_keys": missing_keys,
        "answers": answers,
        "re_estimate_input": {
            "WPU4": (
                "Contract diffs above (if any) are the sequence engine's write-ahead/verify "
                "shapes to build against; RECIPIENTS being empty means the invite/message "
                "response shapes WPU4's outbox verifier reads are still UNPINNED from a real "
                "call, so its estimate should assume the part-A prefix/pagination fixes plus "
                "whatever this run's diffs list, not more."
            ),
            "WPU5": (
                "Detection lag (Q1) and the sent-list cursor (Q7) both need a real accept-cohort "
                "recipient to observe; with RECIPIENTS empty, WPU5's reconciler and high-water-mark "
                "logic can be built against this run's read-side fixtures (relations, sent-invitations, "
                "chat messages) but its own acceptance test still needs a later WPU3b write-half run."
            ),
            "WPU9": (
                "The facade's suppression-freshness and campaign routes are unaffected by "
                "RECIPIENTS being empty; the account/webhook contract diffs this run recorded "
                "(if any) are what WPU9's `UnipileProvider` should build against directly."
            ),
        },
        "not_run": {
            "duplicate_invitation": (
                "This probe never sends the same invitation twice to observe Unipile's dedupe "
                "behaviour (Q3) -- that is WPU12 stage 0 (review F13); this package provokes "
                "no error and graduates no gate."
            ),
            "invalid_recipient": (
                "This probe never targets an invalid or non-existent identifier to observe the "
                "error shape -- that is also WPU12 stage 0 (review F13); this package provokes "
                "no error and graduates no gate."
            ),
        },
        "governor_exception": (
            "This probe runs BEFORE the governor exists, so its writes are bounded by its own "
            "hard counters and allow-list rather than by decide(). What makes that safe is the "
            "arithmetic, not the claim: 2 invitations is under half of ramp W1's 5 a day. The "
            "writes fold into the seat's rolling 7-day window at the first invitations poll as "
            f"source 'human' rows with no actionKey, exactly like a hand-sent invitation. The "
            f"seat's first governed week therefore starts with {n_invitations_this_run} "
            "invitation(s) of consumption already on the books from this run, visible rather "
            "than invisible. The throwaway carries humanReserve 0, which is correct because the "
            "reserve covers unobservable human use and these writes are observed."
        ),
        "known_issue_budget_seed": (
            "allowlist.Budgets.from_runs(tools/linkedin/runs/) seeds from every *wpu3b*.json "
            "report on disk. Review fix 2026-09-18 (round two) taught it to read a report's own "
            "report.calls ledger as evidence, so reports whose rows all stopped before "
            "budgets.charge() seed zero rather than a fail-closed cap. 2026-09-18-wpu3b-part-a.json "
            "(a pre-Budgets report with no report.calls ledger) was fail-closed-charged at every "
            "kind's full cap until 2026-09-18 13:30, when the operator reconciled it BY NAME in "
            "allowlist.RECONCILED_REPORTS with a hand-read spend of 0 against every kind tracked "
            "here (Part A ran before any seat existed: organisation-level reads and one hosted-auth "
            "link; no invitation, message, withdrawal or profile fetch). Any other report the seed "
            "cannot read still fails closed. See this file's own module docstring."
        ),
    }

    # `calls`: one row per PlannedCall this invocation actually enumerated,
    # cross-referenced against what the ledger recorded for it.
    for stg in (ledger._stages.get("reads"), ledger._stages.get("writes")):
        if stg is None:
            continue
        stopped_by_id = {s.id: s for s in stg._stopped}
        for rid in list(stg._arrived):
            stop = stopped_by_id.get(rid)
            extra["calls"].append({
                "id": rid,
                "outcome": stop.reason if stop else "passed",
                "detail": stop.detail if stop else "",
            })

    ended = now_iso()
    print(ledger.render())
    balanced = ledger.balanced()
    if not write_report_flag:
        return 0 if balanced else 1

    path, _report = write_report(
        tool="linkedin", label=label, ledger=ledger, started=started, ended=ended,
        applied=apply, extra=extra, directory=str(RUNS_DIR),
    )
    if path is None:
        print("run report could not be written", file=sys.stderr)
        return 1
    print(f"run report: {path}")
    return 0 if balanced else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m tools.linkedin.probe.contract",
        description="WPU3b contract-validation probe (throwaway seat only). Dry run by default.",
    )
    parser.add_argument("--plan", action="store_true",
                         help="default; identical to no flags. Prints every planned call, issues ZERO calls.")
    parser.add_argument("--apply", action="store_true", help="issue real calls against Unipile.")
    parser.add_argument("--reads-only", action="store_true",
                         help="with --apply: run the read half, never issue a write call "
                              "(probe:not_allowlisted while RECIPIENTS is empty, "
                              "probe:dry_run once a target is named).")
    parser.add_argument("--seat", default=None,
                         help="required with --apply; must equal allowlist.SEAT_LABEL exactly.")
    parser.add_argument("--label", default="wpu3b", help="run-report label (default: wpu3b).")
    parser.add_argument("--no-report", action="store_true", help="skip writing the run report.")
    args = parser.parse_args(argv)

    return run(
        apply=args.apply,
        reads_only=args.reads_only,
        seat=args.seat,
        label=args.label,
        write_report_flag=not args.no_report,
    )


if __name__ == "__main__":
    raise SystemExit(main())
