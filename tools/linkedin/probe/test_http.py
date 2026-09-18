"""
Tests for `tools/linkedin/probe/http.py` (WPU3b unit "U1: allow-list,
budgets and the urllib seam"). Runnable as
`python3 -m tools.linkedin.probe.test_http`, Python 3.14 standard library
only — no pytest, matching this tool's plain script-with-asserts
convention (`tools/linkedin/test_reasons.py`, `tools/linkedin/probe/test_taxonomy.py`).

No network. Every check either calls a pure function (`normalize_base_url`,
a `route_*` builder) or hands `ProbeClient`/`urllib_transport` a fake in
place of the real socket — `urllib_transport` itself is only ever exercised
against a monkeypatched `urllib.request.urlopen`, never a live host.
"""
from __future__ import annotations

import socket
import sys
import urllib.error

from tools.linkedin.probe import http


# ---------------------------------------------------------------------------
# normalize_base_url
# ---------------------------------------------------------------------------

def check_normalize_base_url_adds_scheme_when_absent(passed: list[str]) -> None:
    assert http.normalize_base_url("h:1") == "https://h:1"
    passed.append("PASS: normalize_base_url('h:1') adds the missing https:// scheme")


def check_normalize_base_url_never_doubles_scheme(passed: list[str]) -> None:
    assert http.normalize_base_url("https://h:1") == "https://h:1"
    assert http.normalize_base_url("http://h:1") == "http://h:1"
    passed.append("PASS: normalize_base_url never doubles a scheme already present")


def check_normalize_base_url_strips_whitespace(passed: list[str]) -> None:
    assert http.normalize_base_url("  h:1  ") == "https://h:1"
    passed.append("PASS: normalize_base_url trims surrounding whitespace before checking the scheme")


# ---------------------------------------------------------------------------
# Route builders — exact literal path table.
# ---------------------------------------------------------------------------

def _client(account_id: str = "acct-123") -> http.ProbeClient:
    return http.ProbeClient(base_url="https://h:1", api_key="secret-key",
                             account_id=account_id, transport=lambda *a, **k: None)


def check_route_accounts_list(passed: list[str]) -> None:
    method, path, query, body = http.route_accounts_list()
    assert (method, path) == ("GET", "/api/v1/accounts")
    assert query == {"limit": None, "cursor": None} and body is None
    passed.append("PASS: route_accounts_list() == GET /api/v1/accounts (org-level, no account_id)")


def check_route_account_get(passed: list[str]) -> None:
    method, path, query, body = http.route_account_get("k199MovC")
    assert (method, path, query, body) == ("GET", "/api/v1/accounts/k199MovC", None, None)
    passed.append("PASS: route_account_get(id) == GET /api/v1/accounts/{id}")


def check_route_webhooks_list(passed: list[str]) -> None:
    """The v1 substitution for the v2-only `GET /webhooks/conversations/`
    row (see route_webhooks_list's own docstring): org-level, no
    account_id, no trailing slash."""
    method, path, query, body = http.route_webhooks_list(limit=5)
    assert method == "GET"
    assert path == "/api/v1/webhooks"
    assert query == {"limit": 5, "cursor": None}
    assert body is None
    passed.append("PASS: route_webhooks_list() == GET /api/v1/webhooks (org-level v1 route, "
                   "replacing the v2-only /webhooks/conversations/)")


def check_no_route_puts_the_account_id_in_the_path(passed: list[str]) -> None:
    """Regression lock for run 23's finding: every v2 route this package
    used to build put the account id in the path
    (`/api/v1/{account_id}/users/me/relations`) and every one of them 404'd
    live. On v1 the account id is a query param or a body field — so the
    account id must appear in NO path this client builds."""
    client = _client(account_id="ACCT-IN-PATH")
    routes = [
        client.route_profile("lukaeric"),
        client.route_relations(),
        client.route_invitations_sent(),
        client.route_chats(),
        client.route_chat_messages("chat-1"),
        client.route_send_invitation("ACoAA111"),
        client.route_withdraw_invitation("inv-1"),
        client.route_start_chat("ACoAA111", "hi"),
        client.route_send_message("chat-1", "hi"),
        http.route_accounts_list(),
        http.route_webhooks_list(),
    ]
    for method, path, _query, _body in routes:
        assert "ACCT-IN-PATH" not in path, (method, path)
        assert path.startswith("/api/v1/"), (method, path)
        assert "/users/me/" not in path, (method, path, "a v2 account-in-path route survived")
        assert "/inboxes/" not in path, (method, path, "a v2 inbox route survived")
    passed.append("PASS: no route builder puts the account id in the path, and no v2-only path "
                   "shape (/users/me/..., /inboxes/...) survives anywhere")


def check_route_profile(passed: list[str]) -> None:
    client = _client()
    method, path, query, body = client.route_profile("mahan-javaheri-b70430173")
    assert method == "GET"
    assert path == "/api/v1/users/mahan-javaheri-b70430173"
    assert query == {"account_id": "acct-123", "notify": "false"}
    assert body is None
    method, path, query, body = client.route_profile("someone", notify=True)
    assert query == {"account_id": "acct-123", "notify": "true"}
    passed.append("PASS: route_profile() == GET /api/v1/users/{identifier}?account_id=&notify=, "
                   "notify defaults false and renders lowercase")


def check_route_profile_quotes_the_identifier(passed: list[str]) -> None:
    client = _client()
    _, path, _, _ = client.route_profile("weird/id with space")
    assert "/" not in path.split("/users/", 1)[1]
    assert " " not in path
    passed.append("PASS: route_profile() quotes the identifier path segment")


def check_route_relations(passed: list[str]) -> None:
    client = _client()
    assert client.route_relations() == (
        "GET", "/api/v1/users/relations",
        {"account_id": "acct-123", "limit": None, "cursor": None}, None)
    assert client.route_relations(limit=10, cursor="c1") == (
        "GET", "/api/v1/users/relations",
        {"account_id": "acct-123", "limit": 10, "cursor": "c1"}, None)
    passed.append("PASS: route_relations() == GET /api/v1/users/relations?account_id=&limit=&cursor=")


def check_route_invitations_sent(passed: list[str]) -> None:
    client = _client()
    method, path, query, body = client.route_invitations_sent(limit=1)
    assert method == "GET"
    assert path == "/api/v1/users/invite/sent"
    assert query == {"account_id": "acct-123", "limit": 1, "cursor": None}
    assert body is None
    passed.append("PASS: route_invitations_sent() == GET /api/v1/users/invite/sent?account_id=&limit=&cursor=")


def check_route_chats(passed: list[str]) -> None:
    client = _client()
    method, path, query, body = client.route_chats(limit=5, cursor="c2", after="a1")
    assert method == "GET"
    assert path == "/api/v1/chats"
    assert query == {"account_id": "acct-123", "limit": 5, "cursor": "c2", "after": "a1"}
    assert body is None
    passed.append("PASS: route_chats() == GET /api/v1/chats?account_id=&limit=&cursor=&after=")


def check_route_chat_messages(passed: list[str]) -> None:
    client = _client()
    method, path, query, body = client.route_chat_messages("chat-1", limit=3)
    assert method == "GET"
    assert path == "/api/v1/chats/chat-1/messages"
    # No account_id on this route at all -- the chat id already names the
    # account (reference: chatscontroller_listchatmessages).
    assert query == {"limit": 3, "cursor": None}
    assert body is None
    passed.append("PASS: route_chat_messages() == GET /api/v1/chats/{chat_id}/messages "
                   "(no account_id param on this route)")


def check_route_send_invitation_omits_message_when_absent(passed: list[str]) -> None:
    client = _client()
    method, path, query, body = client.route_send_invitation("ACoAA111")
    assert method == "POST"
    assert path == "/api/v1/users/invite"
    assert query is None
    assert body == {"account_id": "acct-123", "provider_id": "ACoAA111"}
    passed.append("PASS: route_send_invitation() == POST /api/v1/users/invite with "
                   "{account_id, provider_id} and omits 'message' entirely when absent")


def check_route_send_invitation_includes_message_only_when_non_empty(passed: list[str]) -> None:
    client = _client()
    _, _, _, body = client.route_send_invitation("ACoAA111", message="")
    assert body == {"account_id": "acct-123", "provider_id": "ACoAA111"}, \
        "an empty string message must be omitted, not sent as blank"
    _, _, _, body = client.route_send_invitation("ACoAA111", message="hello")
    assert body == {"account_id": "acct-123", "provider_id": "ACoAA111", "message": "hello"}
    passed.append("PASS: route_send_invitation() includes 'message' only when it is non-empty")


def check_route_withdraw_invitation(passed: list[str]) -> None:
    client = _client()
    method, path, query, body = client.route_withdraw_invitation("inv-1")
    assert method == "DELETE", "v1 cancels an invitation with DELETE, not a POST to /cancel"
    assert path == "/api/v1/users/invite/sent/inv-1"
    assert query == {"account_id": "acct-123"}
    assert body is None
    passed.append("PASS: route_withdraw_invitation() == DELETE /api/v1/users/invite/sent/{id}?account_id=")


def check_route_start_chat(passed: list[str]) -> None:
    client = _client()
    method, path, query, body = client.route_start_chat("ACoAA111", "hi there")
    assert method == "POST"
    assert path == "/api/v1/chats"
    assert query is None
    assert isinstance(body, http.Multipart), "POST /chats is multipart/form-data on v1"
    assert body.fields == {"account_id": "acct-123", "attendees_ids": ["ACoAA111"],
                            "text": "hi there"}
    passed.append("PASS: route_start_chat() == POST /api/v1/chats, multipart "
                   "{account_id, attendees_ids, text} -- no inbox segment on v1")


def check_route_send_message(passed: list[str]) -> None:
    client = _client()
    method, path, query, body = client.route_send_message("chat-1", "hi there")
    assert method == "POST"
    assert path == "/api/v1/chats/chat-1/messages"
    assert query is None
    assert isinstance(body, http.Multipart)
    assert body.fields == {"text": "hi there"}
    passed.append("PASS: route_send_message() == POST /api/v1/chats/{chat_id}/messages, "
                   "multipart {text}")


def check_encode_multipart_repeats_a_list_field_and_sets_the_boundary(passed: list[str]) -> None:
    payload, content_type = http.encode_multipart(
        http.Multipart({"account_id": "a1", "attendees_ids": ["p1", "p2"], "text": "hi"})
    )
    assert content_type.startswith("multipart/form-data; boundary=")
    boundary = content_type.split("boundary=", 1)[1]
    text = payload.decode("utf-8")
    assert text.count(f"--{boundary}") == 5, text  # 4 parts + the closing delimiter
    assert text.count('name="attendees_ids"') == 2, "a list field is one repeated part per item"
    assert "p1" in text and "p2" in text and "hi" in text
    assert text.endswith(f"--{boundary}--\r\n")
    passed.append("PASS: encode_multipart() repeats a list field once per item and closes with "
                   "the same boundary it declares in the content type")


def check_multipart_body_lets_the_transport_own_the_content_type(passed: list[str]) -> None:
    """`ProbeClient.call()` must NOT set `Content-Type: application/json` on
    a multipart write -- the boundary is generated inside the transport, so
    the transport is the only place that can set a matching header."""
    seen = {}

    def fake_transport(method, url, headers, body=None, **kwargs):
        seen["headers"] = headers
        seen["body"] = body
        return http.Response(status=201, body={}, text="{}", headers={})

    client = http.ProbeClient(base_url="https://h:1", api_key="k", account_id="a1",
                               transport=fake_transport)
    client.call("POST", "/api/v1/chats", body=http.Multipart({"text": "hi"}))
    assert "Content-Type" not in seen["headers"], seen["headers"]
    assert isinstance(seen["body"], http.Multipart), "the transport sees the structured body"
    passed.append("PASS: a Multipart body reaches the transport unflattened and carries no "
                   "caller-set Content-Type (the transport owns it, boundary and all)")


def check_format_route_renders_a_readable_plan_line(passed: list[str]) -> None:
    client = _client(account_id="{account_id}")
    line = http.format_route(client.route_relations(limit=10))
    assert line == "GET /api/v1/users/relations?account_id={account_id}&limit=10", line
    write_line = http.format_route(client.route_send_invitation("ACoAA1", message="hi"))
    assert write_line.startswith("POST /api/v1/users/invite")
    assert "[json: account_id, provider_id, message]" in write_line, write_line
    chat_line = http.format_route(client.route_start_chat("ACoAA1", "hi"))
    assert "[multipart: account_id, attendees_ids, text]" in chat_line, chat_line
    passed.append("PASS: format_route() renders METHOD path?query plus the body field names, "
                   "leaving a plan-time placeholder readable rather than percent-encoded")


# ---------------------------------------------------------------------------
# ProbeClient — headers, key placement, URL building.
# ---------------------------------------------------------------------------

def check_api_key_present_in_headers(passed: list[str]) -> None:
    seen = {}

    def fake_transport(method, url, headers, body=None, **kwargs):
        seen["headers"] = headers
        return http.Response(status=200, body={}, text="{}", headers={})

    client = http.ProbeClient(base_url="https://h:1", api_key="top-secret",
                               account_id="acct-1", transport=fake_transport)
    client.call("GET", "/api/v1/accounts")
    assert seen["headers"]["X-API-KEY"] == "top-secret"
    assert seen["headers"]["Accept"] == "application/json"
    assert seen["headers"]["Content-Type"] == "application/json"
    assert seen["headers"]["User-Agent"] == http.USER_AGENT
    passed.append("PASS: ProbeClient.call() puts the API key in X-API-KEY, plus Accept/Content-Type/User-Agent")


def check_api_key_absent_from_repr(passed: list[str]) -> None:
    client = http.ProbeClient(base_url="https://h:1", api_key="top-secret",
                               account_id="acct-1", transport=lambda *a, **k: None)
    assert "top-secret" not in repr(client)
    passed.append("PASS: 'top-secret' API key never appears in repr(client)")


def check_api_key_absent_from_built_url(passed: list[str]) -> None:
    seen = {}

    def fake_transport(method, url, headers, body=None, **kwargs):
        seen["url"] = url
        return http.Response(status=200, body={}, text="{}", headers={})

    client = http.ProbeClient(base_url="https://h:1", api_key="top-secret",
                               account_id="acct-1", transport=fake_transport)
    client.call("GET", "/api/v1/accounts", query={"limit": 5})
    assert "top-secret" not in seen["url"]
    assert seen["url"] == "https://h:1/api/v1/accounts?limit=5"
    passed.append("PASS: the API key never appears in the built URL, and non-None query params are urlencoded onto it")


def check_call_omits_query_when_all_values_none(passed: list[str]) -> None:
    seen = {}

    def fake_transport(method, url, headers, body=None, **kwargs):
        seen["url"] = url
        return http.Response(status=200, body={}, text="{}", headers={})

    client = http.ProbeClient(base_url="https://h:1", api_key="k",
                               account_id="acct-1", transport=fake_transport)
    client.call("GET", "/api/v1/x", query={"limit": None, "cursor": None})
    assert seen["url"] == "https://h:1/api/v1/x"
    passed.append("PASS: ProbeClient.call() drops a query dict entirely when every value is None")


def check_call_normalizes_base_url(passed: list[str]) -> None:
    seen = {}

    def fake_transport(method, url, headers, body=None, **kwargs):
        seen["url"] = url
        return http.Response(status=200, body={}, text="{}", headers={})

    client = http.ProbeClient(base_url="h:1", api_key="k", account_id="a", transport=fake_transport)
    client.call("GET", "/api/v1/accounts")
    assert seen["url"] == "https://h:1/api/v1/accounts"
    passed.append("PASS: ProbeClient normalizes a bare host:port base_url through normalize_base_url")


# ---------------------------------------------------------------------------
# Fake transport: one 504 write produces exactly one call (never retried).
# ---------------------------------------------------------------------------

def check_one_504_write_produces_exactly_one_call(passed: list[str]) -> None:
    calls = []

    def flaky_transport(method, url, headers, body=None, **kwargs):
        calls.append((method, url, body))
        return http.Response(status=504, body=None, text="gateway timeout", headers={})

    client = http.ProbeClient(base_url="https://h:1", api_key="k",
                               account_id="acct-1", transport=flaky_transport)
    response = client.call("POST", "/api/v1/chats/chat-1/messages", body=http.Multipart({"text": "hi"}))
    assert response.status == 504
    assert len(calls) == 1, f"expected exactly one call, transport was called {len(calls)} times"
    passed.append("PASS: a fake transport returning 504 on a write is called exactly once — ProbeClient never retries")


# ---------------------------------------------------------------------------
# urllib_transport: never raises, converts failures to Response(status=0).
# ---------------------------------------------------------------------------

class _RaisingOpener:
    """Stands in for `urllib.request.urlopen`, raising whatever this test
    wants instead of ever touching a socket."""

    def __init__(self, to_raise: Exception) -> None:
        self._to_raise = to_raise

    def __call__(self, *args, **kwargs):
        raise self._to_raise


def check_urllib_transport_never_raises_on_urlerror(passed: list[str], monkeypatch_urlopen) -> None:
    with monkeypatch_urlopen(_RaisingOpener(urllib.error.URLError("connection refused"))):
        response = http.urllib_transport("GET", "https://h:1/api/v1/accounts", {"X-API-KEY": "k"})
    assert response.status == 0
    assert response.body is None
    assert "connection refused" in response.error
    passed.append("PASS: urllib_transport converts a URLError to Response(status=0, error=...) instead of raising")


def check_urllib_transport_never_raises_on_socket_timeout(passed: list[str], monkeypatch_urlopen) -> None:
    with monkeypatch_urlopen(_RaisingOpener(socket.timeout("timed out"))):
        response = http.urllib_transport("GET", "https://h:1/api/v1/accounts", {"X-API-KEY": "k"})
    assert response.status == 0
    assert response.body is None
    passed.append("PASS: urllib_transport converts a socket timeout to Response(status=0, ...) instead of raising")


def check_urllib_transport_never_raises_on_generic_oserror(passed: list[str], monkeypatch_urlopen) -> None:
    # Stands in for a TLS handshake failure (ssl.SSLError is an OSError subclass).
    with monkeypatch_urlopen(_RaisingOpener(OSError("certificate verify failed"))):
        response = http.urllib_transport("GET", "https://h:1/api/v1/accounts", {"X-API-KEY": "k"})
    assert response.status == 0
    assert "certificate verify failed" in response.error
    passed.append("PASS: urllib_transport converts a generic OSError (TLS failure) to Response(status=0, ...) instead of raising")


def run() -> list[str]:
    """Every check in this file, run in order. Returns one 'PASS: ...'
    label per check that passed; a failing `assert` raises `AssertionError`
    and stops the run right there, exactly as `test_reasons.py` and
    `test_taxonomy.py` already do it."""
    import contextlib
    import urllib.request as _urllib_request

    @contextlib.contextmanager
    def monkeypatch_urlopen(opener):
        original = _urllib_request.urlopen
        _urllib_request.urlopen = opener
        try:
            yield
        finally:
            _urllib_request.urlopen = original

    passed: list[str] = []
    check_normalize_base_url_adds_scheme_when_absent(passed)
    check_normalize_base_url_never_doubles_scheme(passed)
    check_normalize_base_url_strips_whitespace(passed)
    check_route_accounts_list(passed)
    check_route_account_get(passed)
    check_route_webhooks_list(passed)
    check_no_route_puts_the_account_id_in_the_path(passed)
    check_route_profile(passed)
    check_route_profile_quotes_the_identifier(passed)
    check_route_relations(passed)
    check_route_invitations_sent(passed)
    check_route_chats(passed)
    check_route_chat_messages(passed)
    check_route_send_invitation_omits_message_when_absent(passed)
    check_route_send_invitation_includes_message_only_when_non_empty(passed)
    check_route_withdraw_invitation(passed)
    check_route_start_chat(passed)
    check_route_send_message(passed)
    check_encode_multipart_repeats_a_list_field_and_sets_the_boundary(passed)
    check_multipart_body_lets_the_transport_own_the_content_type(passed)
    check_format_route_renders_a_readable_plan_line(passed)
    check_api_key_present_in_headers(passed)
    check_api_key_absent_from_repr(passed)
    check_api_key_absent_from_built_url(passed)
    check_call_omits_query_when_all_values_none(passed)
    check_call_normalizes_base_url(passed)
    check_one_504_write_produces_exactly_one_call(passed)
    check_urllib_transport_never_raises_on_urlerror(passed, monkeypatch_urlopen)
    check_urllib_transport_never_raises_on_socket_timeout(passed, monkeypatch_urlopen)
    check_urllib_transport_never_raises_on_generic_oserror(passed, monkeypatch_urlopen)
    return passed


def main() -> int:
    try:
        passed = run()
    except AssertionError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for line in passed:
        print(line)
    print(f"PASS: {len(passed)} check(s) in test_http.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
