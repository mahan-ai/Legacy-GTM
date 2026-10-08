"""
Tests for `engine_client.py` — the Python HTTP client over WPU9's ten
facade routes.

Harness shape copied from `tools/ingest/test_provider.py`: a module-level
`check(label, got, want)` collecting into a `FAILURES` list, a `TESTS`
tuple, and `main()` that runs every test and returns 1 if anything failed.

    python3 -m tools.linkedin.test_engine_client

Every test injects `opener=FakeOpener()` — a scripted `(status, body)` per
`(method, path)` that records every request it saw. There is no network
path anywhere in this module.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse

from .engine_client import (
    CANCEL_CODES,
    DEFINITE_STATUSES,
    ENGINE_KEY_ENV,
    ENGINE_KEY_HEADER,
    ENGINE_URL_ENV,
    HOLDING_CHUNK,
    ORDER_REFUSAL_CODES,
    SUPPRESSION_REASONS,
    TIMEOUT_SECONDS,
    EngineAuthError,
    EngineClient,
    EngineConflict,
    EngineError,
    EngineRejected,
    EngineUnknown,
    body_hash,
    normalize_outbound_text,
    order_immutable_hash,
    order_key,
    order_material,
)

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


def expect_raises(label: str, fn, exc_type):
    """Calls `fn()`, expecting exactly `exc_type` (or a subclass). Returns
    the caught exception for further inspection, or `None` on a mismatch
    (recorded as a failure either way)."""
    try:
        fn()
    except exc_type as exc:
        return exc
    except Exception as exc:  # noqa: BLE001 - the whole point is the type check
        FAILURES.append(f"{label}: raised {type(exc).__name__} ({exc}) not {exc_type.__name__}")
        return None
    FAILURES.append(f"{label}: did not raise {exc_type.__name__}")
    return None


# ---------------------------------------------------------------- FakeOpener

class FakeOpener:
    """Scripts one or more `(status, body)` answers per `(method, path)`
    and records every request it saw, as EngineClient's injected `opener`.
    A `(method, path)` with more than one scripted answer is popped in
    order; with exactly one, it is replayed for every further call to that
    same key (used for "every attempt behaves the same way" tests).

    `script_timeout` / `script_urlerror` reproduce the real default
    opener's contract: a transport failure is a RAISED `EngineUnknown`,
    never a returned status."""

    def __init__(self) -> None:
        self._scripts: dict[tuple[str, str], list] = {}
        self.calls: list[dict] = []

    def script(self, method: str, path: str, status: int, body: bytes = b"") -> None:
        self._scripts.setdefault((method, path), []).append(("status", status, body))

    def script_timeout(self, method: str, path: str) -> None:
        self._scripts.setdefault((method, path), []).append(("raise", None, None))

    def script_urlerror(self, method: str, path: str) -> None:
        self._scripts.setdefault((method, path), []).append(("raise", None, None))

    def __call__(self, request, timeout):
        method = request.get_method()
        split = urllib.parse.urlsplit(request.full_url)
        path = split.path + (f"?{split.query}" if split.query else "")
        headers = {k.lower(): v for k, v in request.header_items()}
        self.calls.append({
            "method": method,
            "path": path,
            "body": request.data,
            "headers": headers,
            "timeout": timeout,
        })
        key = (method, path)
        queue = self._scripts.get(key)
        if not queue:
            raise AssertionError(f"FakeOpener: no scripted response for {method} {path}")
        kind, status, body = queue.pop(0) if len(queue) > 1 else queue[0]
        if kind == "raise":
            raise EngineUnknown("engine transport error: scripted failure")
        return status, body


BASE = "https://fake.engine.test"
KEY = "test-facade-key-shhh"


def make_client(opener: FakeOpener, *, dry_run: bool = False,
                 base_url: str = BASE, api_key: str = KEY) -> EngineClient:
    return EngineClient(base_url, api_key, timeout=TIMEOUT_SECONDS, dry_run=dry_run, opener=opener)


def _writes(calls: list[dict], method: str) -> list[dict]:
    return [c for c in calls if c["method"] == method]


# ------------------------------------------------------- 1. the ten routes

def test_list_campaigns_route():
    opener = FakeOpener()
    opener.script("GET", "/campaigns", 200, json.dumps({"campaigns": [], "asOf": 111}).encode())
    client = make_client(opener)
    result = client.list_campaigns()
    check("list_campaigns: result", result, {"campaigns": [], "asOf": 111})
    call = opener.calls[-1]
    check("list_campaigns: method", call["method"], "GET")
    check("list_campaigns: path", call["path"], "/campaigns")
    check("list_campaigns: x-engine-key header", call["headers"].get("x-engine-key"), KEY)
    check("list_campaigns: content-type header", call["headers"].get("content-type"), "application/json")
    check("list_campaigns: accept header", call["headers"].get("accept"), "application/json")


def test_get_campaign_route_found_and_404():
    opener = FakeOpener()
    opener.script("GET", "/campaigns/camp1", 200, json.dumps({"campaignId": "camp1"}).encode())
    opener.script("GET", "/campaigns/missing", 404, b"")
    client = make_client(opener)
    check("get_campaign: found", client.get_campaign("camp1"), {"campaignId": "camp1"})
    check("get_campaign: path", opener.calls[0]["path"], "/campaigns/camp1")
    check("get_campaign: 404 -> None", client.get_campaign("missing"), None)


def test_put_campaign_route():
    opener = FakeOpener()
    opener.script("PUT", "/campaigns/camp1", 200,
                  json.dumps({"campaign": {"campaignId": "camp1"}, "changed": True}).encode())
    client = make_client(opener)
    result = client.put_campaign("camp1", {"name": "Test row"})
    check("put_campaign: changed", result["changed"], True)
    call = opener.calls[-1]
    check("put_campaign: method", call["method"], "PUT")
    check("put_campaign: path", call["path"], "/campaigns/camp1")
    check("put_campaign: body", json.loads(call["body"]), {"name": "Test row"})
    check("put_campaign: x-engine-key header", call["headers"].get("x-engine-key"), KEY)


def test_activate_campaign_route_success():
    opener = FakeOpener()
    opener.script("POST", "/campaigns/camp1/activate", 200,
                  json.dumps({"campaign": {"campaignId": "camp1", "live": True}, "changed": True}).encode())
    client = make_client(opener)
    result = client.activate_campaign("camp1", live=True, by="luka", reason="go live")
    check("activate_campaign: changed", result["changed"], True)
    call = opener.calls[-1]
    check("activate_campaign: method", call["method"], "POST")
    check("activate_campaign: path", call["path"], "/campaigns/camp1/activate")
    check("activate_campaign: body", json.loads(call["body"]),
          {"live": True, "by": "luka", "reason": "go live"})


def test_create_order_route():
    opener = FakeOpener()
    order = {"orderKey": "ok1", "campaignId": "c1", "personId": "p1", "seatId": "s1"}
    opener.script("POST", "/orders", 201,
                  json.dumps({"orderKey": "ok1", "enrollmentId": "e1", "state": "active"}).encode())
    client = make_client(opener)
    result = client.create_order(order)
    check("create_order: enrollmentId", result["enrollmentId"], "e1")
    call = opener.calls[-1]
    check("create_order: method", call["method"], "POST")
    check("create_order: path", call["path"], "/orders")
    check("create_order: body", json.loads(call["body"]), order)
    check("create_order: x-engine-key header", call["headers"].get("x-engine-key"), KEY)


def test_get_order_route():
    opener = FakeOpener()
    opener.script("GET", "/orders/ok1", 200, json.dumps({"orderKey": "ok1", "state": "active"}).encode())
    client = make_client(opener)
    result = client.get_order("ok1")
    check("get_order: state", result["state"], "active")
    check("get_order: path", opener.calls[-1]["path"], "/orders/ok1")


def test_holding_route_single_chunk():
    opener = FakeOpener()
    opener.script("GET", "/orders/holding?personId=p1&personId=p2", 200,
                  json.dumps({"p1": ["active"], "p2": []}).encode())
    client = make_client(opener)
    result = client.holding(["p1", "p2"])
    check("holding: merged result", result, {"p1": {"active"}, "p2": set()})
    check("holding: method", opener.calls[-1]["method"], "GET")


def test_cancel_order_route():
    opener = FakeOpener()
    opener.script("POST", "/orders/cancel", 200, json.dumps({
        "orderKey": "ok1", "enrollmentId": "e1", "state": "cancelled",
        "tombstoned": False, "changed": True,
    }).encode())
    client = make_client(opener)
    result = client.cancel_order(code="sequence:replied", by="luka", order_key="ok1")
    check("cancel_order: state", result["state"], "cancelled")
    call = opener.calls[-1]
    check("cancel_order: method", call["method"], "POST")
    check("cancel_order: path", call["path"], "/orders/cancel")
    check("cancel_order: body", json.loads(call["body"]),
          {"code": "sequence:replied", "by": "luka", "detail": "", "orderKey": "ok1"})


def test_push_suppression_route():
    opener = FakeOpener()
    opener.script("POST", "/suppression", 200,
                  json.dumps({"accepted": 1, "applied": 1, "rejectedAsStale": 0, "asOf": 1000}).encode())
    client = make_client(opener)
    verdict = {"personId": "p1", "state": "clear", "observedAt": 1000, "reasons": []}
    result = client.push_suppression([verdict], as_of=1000)
    check("push_suppression: accepted", result["accepted"], 1)
    call = opener.calls[-1]
    check("push_suppression: path", call["path"], "/suppression")
    check("push_suppression: body", json.loads(call["body"]), {"asOf": 1000, "verdicts": [verdict]})


def test_push_suppression_validates_before_request():
    opener = FakeOpener()
    client = make_client(opener)
    bad_state = {"personId": "p1", "state": "maybe", "observedAt": 1, "reasons": []}
    expect_raises("push_suppression: bad state", lambda: client.push_suppression([bad_state], as_of=1), ValueError)
    bad_reason = {"personId": "p1", "state": "clear", "observedAt": 1, "reasons": ["not_a_real_reason"]}
    expect_raises("push_suppression: bad reason", lambda: client.push_suppression([bad_reason], as_of=1), ValueError)
    over_cap = [{"personId": f"p{i}", "state": "clear", "observedAt": 1, "reasons": []} for i in range(201)]
    expect_raises("push_suppression: over 200 cap", lambda: client.push_suppression(over_cap, as_of=1), ValueError)
    check("push_suppression: no request issued on validation failure", len(opener.calls), 0)


def test_report_daily_route():
    opener = FakeOpener()
    opener.script("GET", "/report/daily?date=2026-09-19", 200, json.dumps({"date": "2026-09-19"}).encode())
    client = make_client(opener)
    result = client.report_daily("2026-09-19")
    check("report_daily: date", result["date"], "2026-09-19")
    check("report_daily: path", opener.calls[-1]["path"], "/report/daily?date=2026-09-19")


def test_api_key_never_in_exception_text():
    opener = FakeOpener()
    opener.script("POST", "/orders", 401, json.dumps({"error": "engine:unauthorized"}).encode())
    client = make_client(opener)
    exc = expect_raises("api key leak check", lambda: client.create_order({"orderKey": "x"}), EngineAuthError)
    if exc is not None:
        check("api key not in exception str", KEY in str(exc), False)
        check("api key not in exception repr", KEY in repr(exc), False)


# ------------------------------------------------- 2. lost response, retry

def test_submit_order_lost_response_then_retry():
    opener = FakeOpener()
    order = {"orderKey": "ok-retry", "campaignId": "c1", "personId": "p1", "seatId": "s1"}
    opener.script_timeout("POST", "/orders")
    opener.script("GET", "/orders/ok-retry", 404, b"")
    opener.script("POST", "/orders", 200,
                  json.dumps({"orderKey": "ok-retry", "enrollmentId": "e1", "state": "active"}).encode())
    client = make_client(opener)
    result = client.submit_order(order, attempts=3)
    check("submit_order retry: created", result["created"], False)
    check("submit_order retry: resolvedBy", result["resolvedBy"], "post")
    check("submit_order retry: orderKey", result["orderKey"], "ok-retry")
    posts = _writes(opener.calls, "POST")
    check("submit_order retry: exactly two POSTs", len(posts), 2)
    check("submit_order retry: byte-identical bodies", posts[0]["body"], posts[1]["body"])
    check("submit_order retry: same orderKey both times",
          json.loads(posts[0]["body"])["orderKey"], json.loads(posts[1]["body"])["orderKey"])


# --------------------------------------------- 3. timeout/500/URLError -> unknown

def test_timeout_raises_unknown_never_rejected():
    opener = FakeOpener()
    opener.script_timeout("POST", "/orders")
    client = make_client(opener)
    expect_raises("timeout -> EngineUnknown", lambda: client.create_order({"orderKey": "x"}), EngineUnknown)


def test_500_raises_unknown():
    opener = FakeOpener()
    opener.script("POST", "/orders", 500, b"")
    client = make_client(opener)
    expect_raises("500 -> EngineUnknown", lambda: client.create_order({"orderKey": "x"}), EngineUnknown)


def test_urlerror_raises_unknown():
    opener = FakeOpener()
    opener.script_urlerror("POST", "/orders")
    client = make_client(opener)
    expect_raises("URLError -> EngineUnknown", lambda: client.create_order({"orderKey": "x"}), EngineUnknown)


# ------------------------------------------------------- 4. the 422 split

def test_422_known_refusal_code_rejected():
    opener = FakeOpener()
    # POST /orders' 422 body is the raw CreateResult (orders.ts's `refused()`),
    # which names the field `code`, never the generic `{error: ...}` shape
    # every other route answers with (review finding, WPU9).
    opener.script("POST", "/orders", 422, json.dumps({"code": "sequence:duplicate_profile"}).encode())
    client = make_client(opener)
    exc = expect_raises("422 known code -> EngineRejected",
                         lambda: client.create_order({"orderKey": "x"}), EngineRejected)
    if exc is not None:
        check("422 known code: exact code", exc.code, "sequence:duplicate_profile")
        check("422 known code: status", exc.status, 422)


def test_422_unknown_code_is_unknown_not_rejected():
    opener = FakeOpener()
    opener.script("POST", "/orders", 422, json.dumps({"code": "totally:unrecognised"}).encode())
    client = make_client(opener)
    expect_raises("422 unrecognised code -> EngineUnknown",
                  lambda: client.create_order({"orderKey": "x"}), EngineUnknown)


# ---------------------------------------------------------- 5. the 409 case

def test_409_raises_conflict():
    opener = FakeOpener()
    opener.script("POST", "/orders", 409, b"{}")
    client = make_client(opener)
    exc = expect_raises("409 -> EngineConflict", lambda: client.create_order({"orderKey": "x"}), EngineConflict)
    if exc is not None:
        check("409: code", exc.code, "order:key_conflict")
        check("409: status", exc.status, 409)


# --------------------------------------------- 6. 404 lookup never a rejection

def test_submit_order_persistent_404_exhausts_and_raises_unknown():
    opener = FakeOpener()
    order = {"orderKey": "ok-exhaust"}
    opener.script_timeout("POST", "/orders")            # every POST times out
    opener.script("GET", "/orders/ok-exhaust", 404, b"")  # every lookup 404s
    client = make_client(opener)
    exc = expect_raises("persistent 404 -> EngineUnknown",
                         lambda: client.submit_order(order, attempts=3), EngineUnknown)
    if exc is not None:
        check("persistent 404: attempts recorded", exc.attempts, 3)
        check("persistent 404: order_key recorded", exc.order_key, "ok-exhaust")
    posts = _writes(opener.calls, "POST")
    gets = _writes(opener.calls, "GET")
    check("persistent 404: three POSTs", len(posts), 3)
    check("persistent 404: two lookups (not after the last attempt)", len(gets), 2)


# -------------------------------------------- 7. order_key / immutable_hash

def test_order_key_and_immutable_hash_properties():
    base = ("camp1", "person1", "seat1", ["h1", "h2"])
    k1 = order_key(*base)
    k2 = order_key(*base)
    check("order_key: deterministic", k1, k2)

    ih1 = order_immutable_hash(*base)
    check("order_key vs immutable_hash: differ over same inputs", k1 == ih1, False)

    check("order_key: changes with campaign_id", k1 == order_key("camp2", "person1", "seat1", ["h1", "h2"]), False)
    check("order_key: changes with person_id", k1 == order_key("camp1", "person2", "seat1", ["h1", "h2"]), False)
    check("order_key: changes with seat_id", k1 == order_key("camp1", "person1", "seat2", ["h1", "h2"]), False)
    check("order_key: changes with body_hashes", k1 == order_key("camp1", "person1", "seat1", ["h1", "h3"]), False)

    check("order_material: newline-joined", order_material("c", "p", "s", ["a", "b"]), "c\np\ns\na\nb")


# ------------------------------------------------------------ 8. body_hash

def test_body_hash_vectors():
    # Computed from convex/sequence.ts's FNV-1a (h=0x811c9dc5; per UTF-16
    # code unit: h ^= c; h = (h * 0x01000193) & 0xFFFFFFFF), verified
    # against sequence.ts's algorithm run in Node for these four inputs.
    check("body_hash: empty string", body_hash(""), "811c9dc5")
    check("body_hash: 'hi'", body_hash("hi"), "683af69a")
    check("body_hash: sign-off with CRLF (normalised first)",
          body_hash("Hi {x}\r\n\n- Luka"), "d325d602")
    check("body_hash: 300-char note", body_hash("n" * 300), "cb1ff1b5")

    # normalize_outbound_text itself: CRLF and lone CR both collapse to LF,
    # and the result is stripped.
    check("normalize_outbound_text: CRLF+CR collapse and strip",
          normalize_outbound_text("  Hello\r\nworld\rfoo  "), "Hello\nworld\nfoo")
    check("body_hash: CRLF and LF bodies hash the same",
          body_hash("a\r\nb"), body_hash("a\nb"))


# --------------------------------------------------- 9. activate re-reads

def test_activate_campaign_unknown_resolves_by_read():
    opener = FakeOpener()
    opener.script("POST", "/campaigns/camp1/activate", 500, b"")
    opener.script("GET", "/campaigns/camp1", 200, json.dumps({"campaignId": "camp1", "live": True}).encode())
    client = make_client(opener)
    result = client.activate_campaign("camp1", live=True, by="luka", reason="resolve")
    check("activate unknown: resolvedByRead", result["resolvedByRead"], True)
    check("activate unknown: changed False", result["changed"], False)
    check("activate unknown: campaign from read", result["campaign"]["live"], True)
    posts = _writes(opener.calls, "POST")
    gets = _writes(opener.calls, "GET")
    check("activate unknown: exactly one activate POST", len(posts), 1)
    check("activate unknown: exactly one campaign GET", len(gets), 1)


def test_activate_campaign_reread_also_unknown_raises():
    opener = FakeOpener()
    opener.script("POST", "/campaigns/camp1/activate", 500, b"")
    opener.script("GET", "/campaigns/camp1", 500, b"")
    client = make_client(opener)
    expect_raises("activate re-read also unknown -> EngineUnknown",
                  lambda: client.activate_campaign("camp1", live=True, by="luka", reason="x"),
                  EngineUnknown)


# ----------------------------------------------------- 10. holding chunking

def test_holding_chunks_250_into_three_gets():
    opener = FakeOpener()
    ids = [f"p{i}" for i in range(250)]
    chunks = [ids[0:100], ids[100:200], ids[200:250]]
    for chunk in chunks:
        query = "&".join(f"personId={pid}" for pid in chunk)
        opener.script("GET", f"/orders/holding?{query}", 200,
                      json.dumps({pid: ["active"] for pid in chunk}).encode())
    client = make_client(opener)
    result = client.holding(ids)
    check("holding chunking: every id present", len(result), 250)
    check("holding chunking: chunk size constant", HOLDING_CHUNK, 100)
    gets = [c for c in opener.calls if c["method"] == "GET" and c["path"].startswith("/orders/holding")]
    check("holding chunking: exactly three GETs", len(gets), 3)


# ------------------------------------------------------ 11. cancel_order guard

def test_cancel_order_bad_code_raises_before_request():
    opener = FakeOpener()
    client = make_client(opener)
    expect_raises("cancel_order bad code -> ValueError",
                  lambda: client.cancel_order(code="not:a:real:code", by="luka", order_key="ok1"),
                  ValueError)
    check("cancel_order bad code: no request issued", len(opener.calls), 0)


def test_cancel_order_missing_ids_raises_before_request():
    opener = FakeOpener()
    client = make_client(opener)
    expect_raises("cancel_order missing ids -> ValueError",
                  lambda: client.cancel_order(code="sequence:replied", by="luka"),
                  ValueError)
    check("cancel_order missing ids: no request issued", len(opener.calls), 0)


def test_cancel_codes_are_the_closed_list():
    check("CANCEL_CODES membership", set(CANCEL_CODES), {
        "sequence:replied", "sequence:unsubscribed", "sequence:do_not_contact",
        "sequence:channel_window_open", "sequence:abandoned_uncertain", "sequence:order_cancelled",
    })


# --------------------------------------------------------------- 12. dry run

def test_dry_run_skips_every_write_route_and_counts_them():
    opener = FakeOpener()  # nothing scripted: any real request raises AssertionError
    client = make_client(opener, dry_run=True)

    r1 = client.create_order({"orderKey": "x"})
    check("dry run create_order", r1.get("dryRun"), True)

    r2 = client.submit_order({"orderKey": "x"})
    check("dry run submit_order resolvedBy", r2.get("resolvedBy"), "post")

    r3 = client.cancel_order(code="sequence:replied", by="luka", order_key="x")
    check("dry run cancel_order", r3.get("dryRun"), True)

    r4 = client.put_campaign("c1", {"name": "x"})
    check("dry run put_campaign", r4.get("dryRun"), True)

    r5 = client.activate_campaign("c1", live=True, by="luka", reason="x")
    check("dry run activate_campaign", r5.get("dryRun"), True)

    r6 = client.push_suppression(
        [{"personId": "p1", "state": "clear", "observedAt": 1, "reasons": []}], as_of=1,
    )
    check("dry run push_suppression", r6.get("dryRun"), True)

    check("dry run: zero requests issued", len(opener.calls), 0)
    check("dry run: writes_skipped counts all six write calls", client.writes_skipped, 6)


def test_dry_run_reads_still_go_out():
    opener = FakeOpener()
    opener.script("GET", "/campaigns", 200, json.dumps({"campaigns": [], "asOf": 1}).encode())
    opener.script("GET", "/campaigns/c1", 200, json.dumps({"campaignId": "c1"}).encode())
    opener.script("GET", "/orders/ok1", 200, json.dumps({"orderKey": "ok1"}).encode())
    opener.script("GET", "/orders/holding?personId=p1", 200, json.dumps({"p1": []}).encode())
    opener.script("GET", "/report/daily", 200, json.dumps({}).encode())
    client = make_client(opener, dry_run=True)
    client.list_campaigns()
    client.get_campaign("c1")
    client.get_order("ok1")
    client.holding(["p1"])
    client.report_daily()
    check("dry run reads: five GETs went out", len(opener.calls), 5)
    check("dry run reads: writes_skipped untouched by reads", client.writes_skipped, 0)


# ------------------------------------------------------------- misc/wiring

def test_definite_statuses_and_order_refusal_codes_closed_sets():
    check("DEFINITE_STATUSES", DEFINITE_STATUSES, frozenset({200, 201, 400, 401, 403, 409, 422}))
    check("ORDER_REFUSAL_CODES", ORDER_REFUSAL_CODES, frozenset({
        "sequence:order_cancelled", "sequence:duplicate_profile",
        "order:key_conflict", "order:malformed", "engine:unauthorized",
        "sequence:note_needs_premium",
    }))
    check("SUPPRESSION_REASONS", set(SUPPRESSION_REASONS), {
        "do_not_contact", "unsubscribed", "cross_channel_reply", "email_window_open",
    })


def test_module_constants_names_and_values():
    check("ENGINE_URL_ENV", ENGINE_URL_ENV, "ENGINE_URL")
    check("ENGINE_KEY_ENV", ENGINE_KEY_ENV, "ENGINE_FACADE_KEY")
    check("ENGINE_KEY_HEADER", ENGINE_KEY_HEADER, "x-engine-key")
    check("TIMEOUT_SECONDS", TIMEOUT_SECONDS, 20)


def test_exception_hierarchy():
    check("EngineUnknown is EngineError", issubclass(EngineUnknown, EngineError), True)
    check("EngineRejected is EngineError", issubclass(EngineRejected, EngineError), True)
    check("EngineConflict is EngineRejected", issubclass(EngineConflict, EngineRejected), True)
    check("EngineAuthError is EngineRejected", issubclass(EngineAuthError, EngineRejected), True)
    check("EngineConflict is not EngineUnknown", issubclass(EngineConflict, EngineUnknown), False)


def test_constructor_reads_env_vars_when_args_omitted():
    had_url = ENGINE_URL_ENV in os.environ
    had_key = ENGINE_KEY_ENV in os.environ
    saved_url = os.environ.get(ENGINE_URL_ENV)
    saved_key = os.environ.get(ENGINE_KEY_ENV)
    try:
        os.environ[ENGINE_URL_ENV] = "https://env.example.test"
        os.environ[ENGINE_KEY_ENV] = "env-fake-key"
        client = EngineClient(opener=lambda req, timeout: (200, b"{}"))
        check("constructor: base_url from env", client.base_url, "https://env.example.test")
        check("constructor: api_key from env", client.api_key, "env-fake-key")
    finally:
        if had_url:
            os.environ[ENGINE_URL_ENV] = saved_url
        else:
            os.environ.pop(ENGINE_URL_ENV, None)
        if had_key:
            os.environ[ENGINE_KEY_ENV] = saved_key
        else:
            os.environ.pop(ENGINE_KEY_ENV, None)


def test_no_network_guard():
    """Every test above already injects `opener=FakeOpener()`. This proves
    it mechanically: monkeypatch `urlopen` to explode, and confirm a
    FakeOpener-backed client never reaches it."""
    import urllib.request as real_urllib_request

    original = real_urllib_request.urlopen

    def boom(*args, **kwargs):
        raise AssertionError("EngineClient must never reach urllib.request.urlopen in tests")

    real_urllib_request.urlopen = boom
    try:
        opener = FakeOpener()
        opener.script("GET", "/campaigns", 200, json.dumps({"campaigns": [], "asOf": 1}).encode())
        client = make_client(opener)
        client.list_campaigns()
    finally:
        real_urllib_request.urlopen = original


# ------------------------------------------------- fixture-scripted scenarios
#
# tools/ingest/fixtures/unipile/orders_responses.json — eleven scenarios,
# keyed by name, each `{status, body}`. This is unit 3's fixture (it also
# drives `test_provider.py`'s WPU9 wiring tests), read here too because it
# is literally an HTTP status/body table and this module is the one that
# turns a status/body pair into a classified outcome. Every scenario below
# lands in exactly one bucket: a plain dict (created/existing/lookup_found),
# `None` (lookup_404), or a specific raised exception type+code — proving
# `_interpret_order_attempt`/`_expect_ok`'s classification end to end
# against the fixture's own scripted bodies, not a second hand-rolled body.

UNIPILE_FIXTURES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "ingest", "fixtures", "unipile",
)


def _orders_fx(name: str) -> tuple[int, bytes]:
    with open(os.path.join(UNIPILE_FIXTURES_DIR, "orders_responses.json")) as f:
        scenario = json.load(f)[name]
    return scenario["status"], json.dumps(scenario["body"]).encode("utf-8")


def test_fixture_created_is_a_plain_created_dict():
    status, body = _orders_fx("created")
    opener = FakeOpener()
    opener.script("POST", "/orders", status, body)
    client = make_client(opener)
    result = client.create_order({"orderKey": "order-fixture-key"})
    check("fixture created: created True", result["created"], True)
    check("fixture created: state planned", result["state"], "planned")


def test_fixture_existing_is_a_plain_dict_created_false():
    status, body = _orders_fx("existing")
    opener = FakeOpener()
    opener.script("POST", "/orders", status, body)
    client = make_client(opener)
    result = client.create_order({"orderKey": "order-fixture-key"})
    check("fixture existing: created False", result["created"], False)
    check("fixture existing: state invite_sent", result["state"], "invite_sent")
    check("fixture existing: same orderKey as created", result["orderKey"], "order-fixture-key")


def test_fixture_key_conflict_raises_engine_conflict():
    status, body = _orders_fx("key_conflict")
    opener = FakeOpener()
    opener.script("POST", "/orders", status, body)
    client = make_client(opener)
    exc = expect_raises("fixture key_conflict", lambda: client.create_order({"orderKey": "order-fixture-key"}),
                        EngineConflict)
    if exc is not None:
        check("fixture key_conflict: code", exc.code, "order:key_conflict")


def test_fixture_duplicate_profile_raises_engine_rejected():
    status, body = _orders_fx("duplicate_profile")
    opener = FakeOpener()
    opener.script("POST", "/orders", status, body)
    client = make_client(opener)
    exc = expect_raises("fixture duplicate_profile", lambda: client.create_order({"orderKey": "order-fixture-key"}),
                        EngineRejected)
    if exc is not None:
        check("fixture duplicate_profile: code", exc.code, "sequence:duplicate_profile")
        check("fixture duplicate_profile: status", exc.status, 422)


def test_fixture_order_cancelled_raises_engine_rejected():
    status, body = _orders_fx("order_cancelled")
    opener = FakeOpener()
    opener.script("POST", "/orders", status, body)
    client = make_client(opener)
    exc = expect_raises("fixture order_cancelled", lambda: client.create_order({"orderKey": "order-fixture-key"}),
                        EngineRejected)
    if exc is not None:
        check("fixture order_cancelled: code", exc.code, "sequence:order_cancelled")


def test_fixture_malformed_raises_engine_rejected():
    status, body = _orders_fx("malformed")
    opener = FakeOpener()
    opener.script("POST", "/orders", status, body)
    client = make_client(opener)
    exc = expect_raises("fixture malformed", lambda: client.create_order({"orderKey": "order-fixture-key"}),
                        EngineRejected)
    if exc is not None:
        check("fixture malformed: code", exc.code, "order:malformed")
        check("fixture malformed: status", exc.status, 400)


def test_fixture_unauthorized_raises_engine_auth_error():
    status, body = _orders_fx("unauthorized")
    opener = FakeOpener()
    opener.script("POST", "/orders", status, body)
    client = make_client(opener)
    exc = expect_raises("fixture unauthorized", lambda: client.create_order({"orderKey": "order-fixture-key"}),
                        EngineAuthError)
    if exc is not None:
        check("fixture unauthorized: code", exc.code, "engine:unauthorized")
        check("fixture unauthorized: status", exc.status, 401)


def test_fixture_server_error_raises_engine_unknown_never_rejected():
    status, body = _orders_fx("server_error")
    opener = FakeOpener()
    opener.script("POST", "/orders", status, body)
    client = make_client(opener)
    expect_raises("fixture server_error", lambda: client.create_order({"orderKey": "order-fixture-key"}),
                  EngineUnknown)


def test_fixture_lookup_404_is_not_present_yet_none():
    status, body = _orders_fx("lookup_404")
    opener = FakeOpener()
    opener.script("GET", "/orders/order-fixture-key", status, body)
    client = make_client(opener)
    check("fixture lookup_404: None means not-present-yet", client.get_order("order-fixture-key"), None)


def test_fixture_lookup_found_is_a_plain_dict():
    status, body = _orders_fx("lookup_found")
    opener = FakeOpener()
    opener.script("GET", "/orders/order-fixture-key", status, body)
    client = make_client(opener)
    result = client.get_order("order-fixture-key")
    check("fixture lookup_found: state", result["state"], "invite_sent")
    check("fixture lookup_found: enrollmentId", result["enrollmentId"], "enr-fixture-1")


def test_fixture_unknown_code_is_unknown_never_a_guessed_rejection():
    status, body = _orders_fx("unknown_code")
    opener = FakeOpener()
    opener.script("POST", "/orders", status, body)
    client = make_client(opener)
    expect_raises("fixture unknown_code", lambda: client.create_order({"orderKey": "order-fixture-key"}),
                  EngineUnknown)


TESTS = (
    test_list_campaigns_route,
    test_get_campaign_route_found_and_404,
    test_put_campaign_route,
    test_activate_campaign_route_success,
    test_create_order_route,
    test_get_order_route,
    test_holding_route_single_chunk,
    test_cancel_order_route,
    test_push_suppression_route,
    test_push_suppression_validates_before_request,
    test_report_daily_route,
    test_api_key_never_in_exception_text,
    test_submit_order_lost_response_then_retry,
    test_timeout_raises_unknown_never_rejected,
    test_500_raises_unknown,
    test_urlerror_raises_unknown,
    test_422_known_refusal_code_rejected,
    test_422_unknown_code_is_unknown_not_rejected,
    test_409_raises_conflict,
    test_submit_order_persistent_404_exhausts_and_raises_unknown,
    test_order_key_and_immutable_hash_properties,
    test_body_hash_vectors,
    test_activate_campaign_unknown_resolves_by_read,
    test_activate_campaign_reread_also_unknown_raises,
    test_holding_chunks_250_into_three_gets,
    test_cancel_order_bad_code_raises_before_request,
    test_cancel_order_missing_ids_raises_before_request,
    test_cancel_codes_are_the_closed_list,
    test_dry_run_skips_every_write_route_and_counts_them,
    test_dry_run_reads_still_go_out,
    test_definite_statuses_and_order_refusal_codes_closed_sets,
    test_module_constants_names_and_values,
    test_exception_hierarchy,
    test_constructor_reads_env_vars_when_args_omitted,
    test_no_network_guard,
    test_fixture_created_is_a_plain_created_dict,
    test_fixture_existing_is_a_plain_dict_created_false,
    test_fixture_key_conflict_raises_engine_conflict,
    test_fixture_duplicate_profile_raises_engine_rejected,
    test_fixture_order_cancelled_raises_engine_rejected,
    test_fixture_malformed_raises_engine_rejected,
    test_fixture_unauthorized_raises_engine_auth_error,
    test_fixture_server_error_raises_engine_unknown_never_rejected,
    test_fixture_lookup_404_is_not_present_yet_none,
    test_fixture_lookup_found_is_a_plain_dict,
    test_fixture_unknown_code_is_unknown_never_a_guessed_rejection,
)


def main(argv: list[str] | None = None) -> int:
    for fn in TESTS:
        fn()

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} engine_client (WPU9 engine-client) tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
