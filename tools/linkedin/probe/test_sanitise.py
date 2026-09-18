"""
Tests for `sanitise.py` — WPU3b's fixture gate. No network, no pytest,
Python 3.14 standard library only, matching this repo's plain
script-with-asserts convention (`tools/linkedin/test_timezones.py`,
`tools/finder/test_finders.py`):

    python3 -m tools.linkedin.probe.test_sanitise

`probe.allowlist` (a sibling unit, built in parallel) is a real dependency
`sanitise.py` imports softly. Most tests here patch the module-level
`sanitise.allowlist` name to a small fake exposing exactly the shape
`sanitise.py` reads (`SEAT_PUBLIC_IDENTIFIER`, `SEAT_MEMBER_ID`,
`SEAT_LABEL`, `recipient_for`, the two probe copy constants) rather than
the real allow-list's actual data — `allowlist.RECIPIENTS` is deliberately
empty until Luka names a recipient, so a fake with a populated recipient is
the only way to test that branch at all. `test_against_the_real_allowlist_*`
runs against the genuine module instead, unpatched, to prove the two
actually agree on shape.

Writes to disk only ever land in a `tempfile.TemporaryDirectory` — never in
`REAL_DIR`, and never in `/tmp` by hand. `test_write_fixture_*` asserts
`REAL_DIR`'s own contents are unchanged before and after, so a regression
that quietly drops the `directory` default can't pass unnoticed.
"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

from tools.linkedin.probe import sanitise


class _FakeRecipient:
    """Mirrors `allowlist.Recipient`'s shape (`.label`, `.public_identifier`,
    `.provider_id`) without importing the real dataclass — this file's job
    is to prove `sanitise.py` reads that shape correctly, not to depend on
    the real class staying importable exactly this way."""

    def __init__(self, label: str, public_identifier: str, provider_id: str | None = None):
        self.label = label
        self.public_identifier = public_identifier
        self.provider_id = provider_id


class FakeAllowlist:
    """Stands in for `probe.allowlist`, matching its real shape
    (`SEAT_PUBLIC_IDENTIFIER`, `SEAT_MEMBER_ID`, `SEAT_LABEL`,
    `recipient_for`, the two probe copy constants) with data this file
    controls — the real `RECIPIENTS` is deliberately empty until Luka names
    one (`allowlist.py`'s own docstring), so this is the only way to test
    the named-recipient branch of `sanitise.py` at all."""

    PROBE_NOTE_TEXT = "Excited to connect, following your work on GTM."
    PROBE_MESSAGE_TEXT = "Thanks for connecting! Wanted to say hello."

    SEAT_LABEL = "fake-seat"
    SEAT_PUBLIC_IDENTIFIER = "fake-seat-public-identifier"
    SEAT_MEMBER_ID = "ACoAAseatprovideridxxx1"

    RECIPIENTS = (
        _FakeRecipient("recipient_1", "fake-recipient-one-public-id",
                       "ADoAArecipientoneprovid"),
    )

    @classmethod
    def recipient_for(cls, identifier: str):
        for recipient in cls.RECIPIENTS:
            if identifier == recipient.public_identifier:
                return recipient
            if recipient.provider_id is not None and identifier == recipient.provider_id:
                return recipient
        return None


_ORIGINAL_ALLOWLIST = sanitise.allowlist


def _install_fake_allowlist() -> None:
    sanitise.allowlist = FakeAllowlist


def _restore_allowlist() -> None:
    sanitise.allowlist = _ORIGINAL_ALLOWLIST


# --------------------------------------------------------------- fixtures


def _real_dir_snapshot() -> set[str]:
    if not sanitise.REAL_DIR.exists():
        return set()
    return {p.name for p in sanitise.REAL_DIR.iterdir()}


# ------------------------------------------------------------------ tests


def test_key_sets_are_disjoint() -> None:
    assert not (sanitise.SECRET_KEYS & sanitise.PII_KEYS)
    assert not (sanitise.SECRET_KEYS & sanitise.FREE_TEXT_KEYS)
    assert not (sanitise.LINK_KEYS & sanitise.PII_KEYS)
    assert not (sanitise.PII_KEYS & sanitise.FREE_TEXT_KEYS)


def test_secret_keys_redacted_case_insensitively() -> None:
    _install_fake_allowlist()
    try:
        body = {
            "Authorization": "Bearer sk-real-secret-value",
            "x-api-key": "abc123",
            "Set-Cookie": "session=xyz; Path=/",
            "unipile-signature": "sha256=deadbeef",
            "nested": {"COOKIE": "another=one", "password": "hunter2"},
        }
        out = sanitise.sanitise(body)
        assert out["Authorization"] == "<redacted:secret>"
        assert out["x-api-key"] == "<redacted:secret>"
        assert out["Set-Cookie"] == "<redacted:secret>"
        assert out["unipile-signature"] == "<redacted:secret>"
        assert out["nested"]["COOKIE"] == "<redacted:secret>"
        assert out["nested"]["password"] == "<redacted:secret>"
    finally:
        _restore_allowlist()


def test_link_keys_redacted() -> None:
    body = {"url": "https://account.unipile.com/abc-bearer-token"}
    out = sanitise.sanitise(body)
    assert out["url"] == "<redacted:secret>"


def test_pii_keys_redacted_generic_for_a_stranger() -> None:
    _install_fake_allowlist()
    try:
        body = {
            "name": "Jane Real Prospect",
            "first_name": "Jane",
            "email": "jane@example.com",
            "phone": "+1-555-0100",
            "headline": "VP of Something",
            "public_identifier": "jane-real-prospect-123",
        }
        out = sanitise.sanitise(body)
        assert out["name"] == "<redacted:name>"
        assert out["first_name"] == "<redacted:first_name>"
        assert out["email"] == "<redacted:email>"
        assert out["phone"] == "<redacted:phone>"
        assert out["headline"] == "<redacted:headline>"
        assert out["public_identifier"] == "<redacted:public_identifier>"
    finally:
        _restore_allowlist()


def test_pii_key_own_identifier_becomes_pseudonym() -> None:
    _install_fake_allowlist()
    try:
        body = {"member_urn": FakeAllowlist.SEAT_MEMBER_ID}
        out = sanitise.sanitise(body)
        assert out["member_urn"] == f"<ours:{FakeAllowlist.SEAT_LABEL}>"

        body2 = {"public_identifier": "fake-recipient-one-public-id"}
        out2 = sanitise.sanitise(body2)
        assert out2["public_identifier"] == "<ours:recipient_1>"
    finally:
        _restore_allowlist()


def test_provider_id_regex_redacted_as_pseudonym_for_a_stranger() -> None:
    # `user_id`, not `sender_id`: this test is about rule 3 (the provider-id
    # REGEX, which fires on any key), and `sender_id` became an identity key
    # in its own right when the v1 field names landed (2026-09-18), so it now
    # takes the flat `<redacted:sender_id>` path instead. `user_id` is still
    # a key with no rule of its own, which is exactly what rule 3 needs to be
    # demonstrated against.
    _install_fake_allowlist()
    try:
        body = {"user_id": "ACoAABcdEFGh12345678"}
        out = sanitise.sanitise(body)
        assert out["user_id"].startswith("<redacted:provider_id:")
        assert len(out["user_id"]) == len("<redacted:provider_id:") + 8 + 1
    finally:
        _restore_allowlist()


def test_urn_anywhere_redacted_even_outside_pii_keys() -> None:
    # URN_RE's type segment is letters-only (no underscore) per its literal
    # spec — "urn:li:member:...", not an underscored type like
    # "urn:li:fsd_profile:...", which this regex does not match.
    _install_fake_allowlist()
    try:
        # A key with no rule of its own -- `connection_urn` itself became an
        # identity key with the v1 field names (2026-09-18) and now takes the
        # flat `<redacted:connection_urn>` path, which would test rule 2, not
        # rule 4.
        body = {"quoted_reference": "urn:li:member:1234567890"}
        out = sanitise.sanitise(body)
        assert out["quoted_reference"].startswith("<redacted:provider_id:")
    finally:
        _restore_allowlist()


def test_own_identifier_gets_ours_label_outside_pii_keys_too() -> None:
    _install_fake_allowlist()
    try:
        body = {"attendee_provider_id": FakeAllowlist.SEAT_MEMBER_ID}
        out = sanitise.sanitise(body)
        assert out["attendee_provider_id"] == f"<ours:{FakeAllowlist.SEAT_LABEL}>"

        body2 = {"user_id": "ADoAArecipientoneprovid"}
        out2 = sanitise.sanitise(body2)
        assert out2["user_id"] == "<ours:recipient_1>"
    finally:
        _restore_allowlist()


def test_two_occurrences_of_same_stranger_stay_linkable() -> None:
    _install_fake_allowlist()
    try:
        # Two rule-less keys (see the note on
        # test_provider_id_regex_redacted_as_pseudonym_for_a_stranger): this
        # is rule 3's linkability, not rule 2's flat redaction.
        body = {"a": {"quoted_id": "ACoAAstranger00000001"},
                "b": {"user_id": "ACoAAstranger00000001"}}
        out = sanitise.sanitise(body)
        assert out["a"]["quoted_id"] == out["b"]["user_id"]
        assert out["a"]["quoted_id"].startswith("<redacted:provider_id:")
    finally:
        _restore_allowlist()


def test_preserved_fields_pass_through_untouched() -> None:
    body = {
        "object": "ChatList",
        "items": [1, 2, 3],
        "cursor": "opaque-cursor-value",
        "total_count": 42,
        "status_counts": {"OK": 1, "STOPPED": 0},
        "chat_id": "chat_abc123",
        "message_id": "msg_def456",
        "invitation_id": "inv_ghi789",
        "is_locked": False,
        "network_distance": "FIRST_DEGREE",
        "message_type": "INVITATION_REQUEST",
        "is_sender": True,
        "type": "MESSAGING_MEMBER",
        "title": "Some title",
        "detail": "Some detail",
        "req_id": "req-001",
        "status": "OK",
        "sources": [{"id": "src_1", "status": "OK"}],
        "proxy": {"country": "ae"},
        "created_at": "2026-09-18T10:00:00Z",
        "count": 7,
        "ratio": 0.5,
        "nothing": None,
    }
    original = copy.deepcopy(body)
    out = sanitise.sanitise(body)
    assert out == original
    assert body == original  # pure: input untouched


def test_free_text_probe_copy_kept_verbatim() -> None:
    _install_fake_allowlist()
    try:
        body = {"text": FakeAllowlist.PROBE_NOTE_TEXT}
        out = sanitise.sanitise(body)
        assert out["text"] == FakeAllowlist.PROBE_NOTE_TEXT

        body2 = {"message": FakeAllowlist.PROBE_MESSAGE_TEXT}
        out2 = sanitise.sanitise(body2)
        assert out2["message"] == FakeAllowlist.PROBE_MESSAGE_TEXT
    finally:
        _restore_allowlist()


def test_free_text_non_probe_copy_redacted() -> None:
    _install_fake_allowlist()
    try:
        body = {"text": "hey want to grab coffee sometime, real prospect here"}
        out = sanitise.sanitise(body)
        assert out["text"] == "<redacted:text>"

        body2 = {"body": "some other free text nobody scripted"}
        out2 = sanitise.sanitise(body2)
        assert out2["body"] == "<redacted:text>"
    finally:
        _restore_allowlist()


def test_free_text_key_holding_a_nested_object_recurses_instead_of_redacting() -> None:
    # "body" doubles as an envelope-style key in some shapes; when its value
    # isn't a string, rule 5 does not apply — recurse normally instead.
    body = {"body": {"object": "Whatever", "count": 3}}
    out = sanitise.sanitise(body)
    assert out == {"body": {"object": "Whatever", "count": 3}}


def test_secret_substring_redacted_anywhere_regardless_of_key() -> None:
    secrets = ("sk-live-abc123XYZ",)
    body = {"detail": "call failed, key sk-live-abc123XYZ was rejected"}
    out = sanitise.sanitise(body, secrets=secrets)
    assert out["detail"] == "<redacted:secret>"


def test_idempotent_across_every_rule() -> None:
    _install_fake_allowlist()
    try:
        body = {
            "authorization": "Bearer real-secret",
            "email": "stranger@example.com",
            "member_urn": "urn:li:fsd_profile:ACoAAseatprovideridxxx1",
            "sender_id": "ACoAAstranger00000002",
            "text": "just chatting, nothing scripted",
            "note": {"text": FakeAllowlist.PROBE_NOTE_TEXT},
            "list": ["ACoAAstranger00000002", {"phone": "+1-555-0101"}],
        }
        once = sanitise.sanitise(body)
        twice = sanitise.sanitise(once)
        assert once == twice
    finally:
        _restore_allowlist()


def test_sanitise_does_not_mutate_input() -> None:
    body = {"a": [1, {"email": "x@example.com"}], "b": "keep"}
    snapshot = copy.deepcopy(body)
    sanitise.sanitise(body)
    assert body == snapshot


def test_deeply_nested_structure() -> None:
    _install_fake_allowlist()
    try:
        body = {
            "items": [
                {"user": {"email": "a@example.com", "provider_id": "ACoAAdeep0000001"}},
                {"user": {"email": "b@example.com", "provider_id": FakeAllowlist.SEAT_MEMBER_ID}},
            ]
        }
        out = sanitise.sanitise(body)
        assert out["items"][0]["user"]["email"] == "<redacted:email>"
        assert out["items"][0]["user"]["provider_id"].startswith("<redacted:provider_id:")
        assert out["items"][1]["user"]["provider_id"] == f"<ours:{FakeAllowlist.SEAT_LABEL}>"
    finally:
        _restore_allowlist()


def test_scan_clean_on_sanitised_output() -> None:
    _install_fake_allowlist()
    try:
        body = {
            "authorization": "Bearer real-secret",
            "email": "stranger@example.com",
            "sender_id": "ACoAAstranger00000003",
            "text": "unscripted free text",
        }
        clean = sanitise.sanitise(body, secrets=("Bearer real-secret",))
        assert sanitise.scan(clean, secrets=("Bearer real-secret",)) == []
    finally:
        _restore_allowlist()


def test_scan_detects_surviving_secret_key() -> None:
    dirty = {"headers": {"authorization": "Bearer still-raw"}}
    findings = sanitise.scan(dirty)
    assert any("secret key not redacted" in f for f in findings)


def test_scan_detects_surviving_provider_id() -> None:
    dirty = {"body": {"sender_id": "ACoAArawuntouched0001"}}
    findings = sanitise.scan(dirty)
    assert any("looks like a provider id or urn" in f for f in findings)


def test_scan_detects_raw_secret_substring() -> None:
    dirty = {"detail": "leaked sk-live-abc123XYZ in the clear"}
    findings = sanitise.scan(dirty, secrets=("sk-live-abc123XYZ",))
    assert any("contains a raw secret" in f for f in findings)


def test_scan_ignores_already_sanitised_tokens() -> None:
    clean = {"authorization": "<redacted:secret>", "sender_id": "<ours:seat>"}
    assert sanitise.scan(clean) == []


# ------------------------------------------------------------ write_fixture


def test_write_fixture_happy_path() -> None:
    _install_fake_allowlist()
    before = _real_dir_snapshot()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            path = sanitise.write_fixture(
                "accounts_list",
                call="GET /api/v1/accounts",
                status=200,
                headers={"authorization": "Bearer secret-value"},
                body={"object": "AccountList", "items": [], "cursor": None},
                note="a probe test fixture",
                observations=["nothing to see"],
                secrets=("secret-value",),
                directory=tmp_dir,
            )
            assert path == tmp_dir / "accounts_list.json"
            assert path.exists()
            data = json.loads(path.read_text())
            assert data["_source"] == "live-probe"
            assert data["_call"] == "GET /api/v1/accounts"
            assert data["_note"] == "a probe test fixture"
            assert data["status"] == 200
            assert data["headers"]["authorization"] == "<redacted:secret>"
            assert data["body"] == {"object": "AccountList", "items": [], "cursor": None}
            assert data["_observations"] == ["nothing to see"]
            assert any("secret_key" in r for r in data["_redactions"])
            assert path.read_text().endswith("\n")
    finally:
        _restore_allowlist()
        assert _real_dir_snapshot() == before


def test_write_fixture_appends_json_extension() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        path = sanitise.write_fixture(
            "already_named.json", call="GET /x", status=200, headers={},
            body={}, note="n", directory=tmp_dir,
        )
        assert path.name == "already_named.json"

        path2 = sanitise.write_fixture(
            "no_extension", call="GET /x", status=200, headers={},
            body={}, note="n", directory=tmp_dir,
        )
        assert path2.name == "no_extension.json"


def test_write_fixture_rejects_path_separator_and_writes_nothing() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for bad_name in ("../escape", "sub/dir", "sub\\dir", "", ".", ".."):
            raised = False
            try:
                sanitise.write_fixture(
                    bad_name, call="GET /x", status=200, headers={}, body={},
                    note="n", directory=tmp_dir,
                )
            except sanitise.SanitiserError:
                raised = True
            assert raised, f"expected SanitiserError for name={bad_name!r}"
        assert list(tmp_dir.iterdir()) == []


def test_write_fixture_refuses_when_scan_finds_dirt_and_writes_nothing() -> None:
    # Forces the refusal path directly: scan() is patched to report a
    # finding regardless of input, so this test proves the *contract*
    # (SanitiserError -> nothing written) independent of any specific
    # dirty payload. scan()'s own correctness is covered separately above.
    original_scan = sanitise.scan
    sanitise.scan = lambda value, *, secrets=(): ["forced dirty finding"]
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            raised = False
            try:
                sanitise.write_fixture(
                    "would_be_dirty", call="GET /x", status=200, headers={},
                    body={}, note="n", directory=tmp_dir,
                )
            except sanitise.SanitiserError:
                raised = True
            assert raised
            assert list(tmp_dir.iterdir()) == []
    finally:
        sanitise.scan = original_scan


def test_write_fixture_never_touches_real_dir_by_default_signature() -> None:
    # The default parameter itself must be REAL_DIR, so a caller who forgets
    # to pass `directory=` in production still lands in the one true place.
    import inspect
    sig = inspect.signature(sanitise.write_fixture)
    assert sig.parameters["directory"].default == sanitise.REAL_DIR


# ------------------------------------------------------- allowlist fallback


def test_sanitise_is_fail_closed_when_allowlist_is_unavailable() -> None:
    sanitise.allowlist = None
    try:
        # An identifier that WOULD be "ours" under the real/fake allow-list
        # is treated as a stranger's when the module can't be consulted —
        # never silently treated as safe/own.
        out = sanitise.pseudonym("ACoAAseatprovideridxxx1")
        assert out.startswith("<redacted:provider_id:")
        body = sanitise.sanitise({"text": "anything at all"})
        assert body["text"] == "<redacted:text>"
    finally:
        _restore_allowlist()


def test_against_the_real_allowlist_seat_and_probe_copy() -> None:
    # Unpatched — exercises the genuine tools.linkedin.probe.allowlist
    # module (not the fake) to prove the two actually agree on shape.
    # RECIPIENTS is deliberately empty in the real module (see its
    # docstring), so this only covers the seat and the probe-copy
    # constants, not the named-recipient branch.
    from tools.linkedin.probe import allowlist as real_allowlist

    assert sanitise.allowlist is real_allowlist
    out = sanitise.sanitise({"member_urn": real_allowlist.SEAT_MEMBER_ID})
    assert out["member_urn"] == f"<ours:{real_allowlist.SEAT_LABEL}>"

    out2 = sanitise.sanitise({"public_identifier": real_allowlist.SEAT_PUBLIC_IDENTIFIER})
    assert out2["public_identifier"] == f"<ours:{real_allowlist.SEAT_LABEL}>"

    kept = sanitise.sanitise({"text": real_allowlist.PROBE_NOTE_TEXT,
                               "message": real_allowlist.PROBE_MESSAGE_TEXT})
    assert kept["text"] == real_allowlist.PROBE_NOTE_TEXT
    assert kept["message"] == real_allowlist.PROBE_MESSAGE_TEXT

    # A real recipient can't be asserted against (RECIPIENTS is empty by
    # design), but the lookup path itself must not raise on a miss.
    assert real_allowlist.recipient_for("someone-not-on-the-list") is None


def test_hosted_auth_body_url_redacted_object_preserved() -> None:
    # U2 fixture row: {"object":"HostedAuthUrl","url":"https://account.unipile.com/<token>"}
    body = {"object": "HostedAuthUrl", "url": "https://account.unipile.com/abcXYZtoken123"}
    out = sanitise.sanitise(body)
    assert out["url"] == "<redacted:secret>"
    assert out["object"] == "HostedAuthUrl"


def test_live_account_shape_pii_redacted_structural_fields_preserved() -> None:
    # U2 fixture row: the verified 2026-09-18 live account shape.
    _install_fake_allowlist()
    try:
        body = {
            "object": "Account", "name": "Real Person Name", "type": "LINKEDIN",
            "created_at": "2026-09-18T10:00:00Z", "id": "acct_live_1",
            "sources": [{"id": "src_1", "status": "OK"}],
            "connection_params": {"im": {
                "id": "internal-im-id-1",
                "publicIdentifier": "real-stranger-public-id",
                "username": "real.stranger",
                "connection_method": "hosted_auth",
                "organizations": [{"name": "Acme Corp", "mailbox_urn": "urn:li:mailbox:1",
                                    "organization_urn": "urn:li:organization:1",
                                    "messaging_enabled": True}],
                "proxy": {"country": "ae"},
            }},
        }
        out = sanitise.sanitise(body)
        # redacted or pseudonymised
        assert out["name"] == "<redacted:name>"
        assert out["connection_params"]["im"]["username"] == "<redacted:username>"
        assert out["connection_params"]["im"]["publicIdentifier"] == "<redacted:publicIdentifier>"
        org = out["connection_params"]["im"]["organizations"][0]
        assert org["mailbox_urn"] == "<redacted:mailbox_urn>"
        assert org["organization_urn"] == "<redacted:organization_urn>"
        assert org["name"] == "<redacted:name>"
        # preserved verbatim
        assert out["sources"][0]["status"] == "OK"
        assert out["connection_params"]["im"]["proxy"]["country"] == "ae"
        assert out["type"] == "LINKEDIN"
        assert out["created_at"] == "2026-09-18T10:00:00Z"
        assert out["id"] == "acct_live_1"
        assert out["sources"][0]["id"] == "src_1"
        assert out["connection_params"]["im"]["connection_method"] == "hosted_auth"
        assert org["messaging_enabled"] is True
    finally:
        _restore_allowlist()


def test_relations_page_stranger_redacted_named_recipient_pseudonymised_repeat_id_linkable() -> None:
    # U2 fixture row: a relations page carrying a stranger's items[].user.id
    # and display_name (both redacted), a NAMED recipient's provider id
    # (-> "<ours:{label}>"), and the same stranger id twice (-> same
    # hashed token twice).
    _install_fake_allowlist()
    try:
        page = {
            "object": "RelationList",
            "items": [
                {"user": {"id": "ACoAAstranger00001", "display_name": "Jane Stranger"}},
                {"user": {"id": "ADoAArecipientoneprovid", "display_name": "Our Recipient"}},
                {"user": {"id": "ACoAAstranger00001", "display_name": "Jane Stranger"}},
            ],
            "cursor": None,
        }
        out = sanitise.sanitise(page)
        stranger_0 = out["items"][0]["user"]
        recipient = out["items"][1]["user"]
        stranger_2 = out["items"][2]["user"]
        assert stranger_0["display_name"] == "<redacted:display_name>"
        assert stranger_0["id"].startswith("<redacted:provider_id:")
        assert recipient["id"] == "<ours:recipient_1>"
        assert stranger_0["id"] == stranger_2["id"], "the same stranger id must produce the same hashed token twice"
    finally:
        _restore_allowlist()


def test_messages_page_real_text_redacted_probe_message_text_kept() -> None:
    # U2 fixture row: a messages page whose items[].text is a real person's
    # words ("<redacted:text>"), and a message whose text equals
    # allowlist.PROBE_MESSAGE_TEXT preserved verbatim.
    _install_fake_allowlist()
    try:
        page = {
            "object": "MessageList",
            "items": [
                {"id": "m1", "text": "Hey, are we still on for coffee tomorrow?"},
                {"id": "m2", "text": FakeAllowlist.PROBE_MESSAGE_TEXT},
            ],
            "cursor": None,
        }
        out = sanitise.sanitise(page)
        assert out["items"][0]["text"] == "<redacted:text>"
        assert out["items"][1]["text"] == FakeAllowlist.PROBE_MESSAGE_TEXT
    finally:
        _restore_allowlist()


def test_headers_secret_keys_redacted_rate_limit_and_retry_after_preserved() -> None:
    # U2 fixture row: set-cookie/authorization/x-api-key/unipile-signature
    # all redacted, while retry-after and any x-ratelimit-* header is
    # preserved (Q10's only evidence).
    headers = {
        "set-cookie": "sid=abc123; Path=/",
        "authorization": "Bearer real-token",
        "x-api-key": "real-key",
        "unipile-signature": "t=1700000000,v0=deadbeef",
        "retry-after": "30",
        "x-ratelimit-remaining": "5",
        "x-ratelimit-limit": "100",
    }
    out = sanitise.sanitise(headers)
    assert out["set-cookie"] == "<redacted:secret>"
    assert out["authorization"] == "<redacted:secret>"
    assert out["x-api-key"] == "<redacted:secret>"
    assert out["unipile-signature"] == "<redacted:secret>"
    assert out["retry-after"] == "30"
    assert out["x-ratelimit-remaining"] == "5"
    assert out["x-ratelimit-limit"] == "100"


def test_rfc7807_error_body_passes_through_unchanged() -> None:
    # U2 fixture row: {status,type:"errors/resource_not_found",title,detail}
    # -> passes through unchanged (type/title/detail/req_id are contract
    # evidence, never PII).
    body = {"status": 404, "type": "errors/resource_not_found", "title": "Not Found",
            "detail": "no such account", "req_id": "req-1"}
    out = sanitise.sanitise(body)
    assert out == body


def test_deeply_nested_and_url_embedded_secret_is_fully_redacted() -> None:
    # U2 fixture row: a body carrying the live UNIPILE_API_KEY value nested
    # three levels deep and again inside a URL query string, with
    # secrets=(key,). Verified empirically: sanitise() catches BOTH
    # occurrences via the generic secret-substring rule (any string leaf,
    # any key) plus the "url" LINK_KEYS wipe, so scan() on the sanitised
    # result is clean and write_fixture succeeds -- the ROBUSTNESS this
    # unit's spec is checking for, not a forced failure. The independent
    # scan()-on-the-RAW-body check (below) is what proves scan() itself can
    # find both occurrences on its own, as its own diagnostic capability.
    secret = "sk_live_deeply_nested_and_url_secret_ABC123"
    dirty_body = {
        "level1": {"level2": {"level3_note": f"internal debug value={secret} end"}},
        "meta": {"callback_url": f"https://hooks.example.com/cb?api_key={secret}&x=1"},
    }
    raw_findings = sanitise.scan(dirty_body, secrets=(secret,))
    assert len(raw_findings) == 2, raw_findings

    sanitised = sanitise.sanitise(dirty_body, secrets=(secret,))
    assert secret not in json.dumps(sanitised)
    clean_findings = sanitise.scan(sanitised, secrets=(secret,))
    assert clean_findings == []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        path = sanitise.write_fixture(
            "deeply_nested_secret", call="GET /x", status=200, headers={},
            body=dirty_body, note="n", secrets=(secret,), directory=tmp_dir,
        )
        assert path.exists()
        assert secret not in path.read_text()


def test_write_fixture_refuses_when_a_secret_survives_sanitise_undetected_by_its_own_rules() -> None:
    # Defense-in-depth companion to the row above: if a future change to
    # sanitise() ever let a raw secret slip through unredacted, scan()'s
    # OWN independent secrets check (not a replay of sanitise()'s rules)
    # must still catch it and refuse the write -- simulated here by
    # patching sanitise() to identity so the raw secret reaches write_fixture's
    # internal scan() step unredacted.
    secret = "sk_live_would_survive_if_sanitise_had_a_bug"
    original = sanitise._sanitise_and_log
    sanitise._sanitise_and_log = lambda value, secrets, root: (value, [])
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            raised = False
            try:
                sanitise.write_fixture(
                    "should_not_exist", call="GET /x", status=200, headers={},
                    body={"nested": {"deep": {"value": secret}}}, note="n",
                    secrets=(secret,), directory=tmp_dir,
                )
            except sanitise.SanitiserError:
                raised = True
            assert raised
            assert not (tmp_dir / "should_not_exist.json").exists()
            assert list(tmp_dir.iterdir()) == []
    finally:
        sanitise._sanitise_and_log = original


def test_pseudonym_deterministic() -> None:
    a = sanitise.pseudonym("ACoAArepeatvalue000001")
    b = sanitise.pseudonym("ACoAArepeatvalue000001")
    assert a == b


def test_idempotent_across_every_u2_fixture_row() -> None:
    # U2's own last row: sanitise(sanitise(x)) == sanitise(x) for every
    # fixture shape named above, checked here as one pass over all of them.
    _install_fake_allowlist()
    try:
        secret = "sk_live_idem_check_ABC123"
        bodies = [
            {"object": "HostedAuthUrl", "url": "https://account.unipile.com/abcXYZtoken123"},
            {"object": "Account", "name": "Real Person", "connection_params": {
                "im": {"publicIdentifier": "real-stranger-id", "proxy": {"country": "ae"}}}},
            {"object": "RelationList", "items": [
                {"user": {"id": "ACoAAstranger00001", "display_name": "Jane Stranger"}},
                {"user": {"id": "ADoAArecipientoneprovid", "display_name": "Our Recipient"}},
            ], "cursor": None},
            {"object": "MessageList", "items": [
                {"id": "m1", "text": "real free text"},
                {"id": "m2", "text": FakeAllowlist.PROBE_MESSAGE_TEXT},
            ]},
            {"set-cookie": "sid=x", "authorization": "Bearer y", "retry-after": "30",
             "x-ratelimit-remaining": "5"},
            {"status": 404, "type": "errors/resource_not_found", "title": "Not Found",
             "detail": "no such account", "req_id": "req-1"},
            {"deep": {"a": {"b": f"value={secret}"}}, "url": f"https://x.example.com?k={secret}"},
        ]
        for body in bodies:
            once = sanitise.sanitise(body, secrets=(secret,))
            twice = sanitise.sanitise(once, secrets=(secret,))
            assert once == twice, body
    finally:
        _restore_allowlist()


# --------------------------------------------------------------- runner


def test_v1_invitation_list_page_with_a_stranger_is_fully_scrubbed() -> None:
    """The exact shape the live throwaway seat returns TODAY.

    `GET /api/v1/users/invite/sent` on the pinned throwaway already carries
    one pending invitation to a real third party — that person's display
    name, LinkedIn member id, public slug and profile photo, plus the
    inviter block naming the seat itself. Every one of those fields is a v1
    NAME this file had never seen before run 23, and a fixture written
    before they were added would have put a stranger's identity into git
    history verbatim. This asserts the whole page comes out clean, and that
    the structural evidence (the envelope, the object names, the cursor,
    the timestamps) survives intact — a scrub that destroyed those would be
    just as useless.
    """
    _install_fake_allowlist()
    try:
        page = {
            "object": "InvitationList",
            "items": [{
                "object": "InvitationSent",
                "id": "7493218861230000001",
                "invited_user": "Jane Q Stranger",
                "invited_user_id": "ACoAAstrangerprovider01",
                "invited_user_public_id": "jane-q-stranger-9a8b7c",
                "invited_user_description": "VP Operations at Some Real Company",
                "invited_user_profile_picture_url":
                    "https://media.licdn.com/dms/image/v2/D4E03AQH/profile-photo.jpg",
                "date": "Sent 1 month ago",
                "parsed_datetime": "2026-08-18T09:12:00.000Z",
                "invitation_text": "Hi Jane, we met at the conference last week.",
                "inviter": {
                    "inviter_name": "Mahan Javaheri",
                    "inviter_id": FakeAllowlist.SEAT_MEMBER_ID,
                    "inviter_public_identifier": FakeAllowlist.SEAT_PUBLIC_IDENTIFIER,
                    "inviter_description": "Building things",
                },
                "specifics": {"provider": "LINKEDIN", "shared_secret": "abc-shared"},
            }],
            "cursor": None,
        }
        out = sanitise.sanitise(page)
        item = out["items"][0]

        # Every third-party identity field replaced.
        assert item["invited_user"] == "<redacted:invited_user>"
        assert item["invited_user_id"] == "<redacted:invited_user_id>"
        assert item["invited_user_public_id"] == "<redacted:invited_user_public_id>"
        assert item["invited_user_description"] == "<redacted:invited_user_description>"
        assert item["invited_user_profile_picture_url"] == \
            "<redacted:invited_user_profile_picture_url>"
        # The stranger's own words, gone; ours would have been kept.
        assert item["invitation_text"] == "<redacted:text>"
        # The inviter block is the seat itself -- ours, so it stays legible
        # as `<ours:...>` rather than becoming an anonymous redaction.
        assert item["inviter"]["inviter_id"] == f"<ours:{FakeAllowlist.SEAT_LABEL}>"
        assert item["inviter"]["inviter_public_identifier"] == f"<ours:{FakeAllowlist.SEAT_LABEL}>"
        assert item["inviter"]["inviter_name"] == "<redacted:inviter_name>"

        # Structural evidence preserved verbatim -- this is what the fixture
        # is FOR.
        assert out["object"] == "InvitationList"
        assert item["object"] == "InvitationSent"
        assert item["id"] == "7493218861230000001"
        assert item["date"] == "Sent 1 month ago"
        assert item["parsed_datetime"] == "2026-08-18T09:12:00.000Z"
        assert out["cursor"] is None
        assert item["specifics"]["provider"] == "LINKEDIN"

        # And the independent second reviewer agrees it is clean.
        assert sanitise.scan(out) == []

        # Nothing of the stranger survives anywhere in the serialised text.
        text = json.dumps(out)
        for leak in ("Jane", "Stranger", "jane-q-stranger-9a8b7c", "ACoAAstrangerprovider01",
                     "media.licdn.com", "conference", "Some Real Company"):
            assert leak not in text, leak
    finally:
        _restore_allowlist()


def test_media_licdn_url_is_redacted_under_any_key() -> None:
    """A LinkedIn media URL identifies a member on its own, and v1 hands one
    back under several names this file cannot enumerate ahead of time
    (`profile_picture_url`, `invited_user_profile_picture_url`, an
    attachment's own url, a nested organisation logo). Rule 3's sibling
    matches the VALUE, so an unknown key is not a hole -- and `scan()`
    checks for it independently."""
    _install_fake_allowlist()
    try:
        body = {"some_unknown_key":
                "https://media.licdn.com/dms/image/v2/D4E03AQ/company-logo_100_100/0/1"}
        out = sanitise.sanitise(body)
        assert out["some_unknown_key"] == "<redacted:media_url>"
        assert sanitise.scan(out) == []
        assert sanitise.scan(body) != [], "scan() must catch a raw media URL on its own"
    finally:
        _restore_allowlist()


def test_v1_relations_page_flat_items_are_scrubbed_and_shape_kept() -> None:
    """v1's `UserRelation` is FLAT -- `member_id`, `member_urn`,
    `public_identifier`, `first_name` sit directly on the item, not under a
    `user` object the way the v2 shape had them. Every one of those is an
    identity field; `created_at` and the envelope are the evidence."""
    _install_fake_allowlist()
    try:
        page = {
            "object": "UserRelationsList",
            "items": [{
                "object": "UserRelation",
                "first_name": "Jane", "last_name": "Stranger",
                "headline": "VP Operations",
                "public_identifier": "jane-q-stranger-9a8b7c",
                "public_profile_url": "https://www.linkedin.com/in/jane-q-stranger-9a8b7c",
                "created_at": 1755500000000,
                "member_id": "ACoAAstrangerprovider01",
                "member_urn": "urn:li:member:1234567890",
                "connection_urn": "urn:li:fs_connection:1234567890",
                "profile_picture_url": "https://media.licdn.com/dms/image/v2/x/photo.jpg",
            }],
            "cursor": "cursor-token-1",
        }
        out = sanitise.sanitise(page)
        item = out["items"][0]
        for key in ("first_name", "last_name", "headline", "public_identifier",
                     "public_profile_url", "member_id", "member_urn", "connection_urn",
                     "profile_picture_url"):
            assert item[key] == f"<redacted:{key}>", (key, item[key])
        assert item["object"] == "UserRelation"
        assert item["created_at"] == 1755500000000
        assert out["cursor"] == "cursor-token-1"
        assert sanitise.scan(out) == []
        text = json.dumps(out)
        for leak in ("Jane", "Stranger", "jane-q-stranger", "urn:li:", "licdn.com"):
            assert leak not in text, leak
    finally:
        _restore_allowlist()


def test_pii_key_holding_a_list_keeps_its_list_shape() -> None:
    """`attendees_ids` is an ARRAY of provider ids. Replacing the whole list
    with one string would scrub it correctly and destroy the shape WPU4
    reads off the fixture -- so each item is redacted and the array stays an
    array, one entry per attendee."""
    _install_fake_allowlist()
    try:
        body = {"attendees_ids": ["ACoAAstranger00000001", FakeAllowlist.SEAT_MEMBER_ID]}
        out = sanitise.sanitise(body)
        assert isinstance(out["attendees_ids"], list)
        assert len(out["attendees_ids"]) == 2
        assert out["attendees_ids"][0] == "<redacted:attendees_ids>"
        assert out["attendees_ids"][1] == f"<ours:{FakeAllowlist.SEAT_LABEL}>"
        assert sanitise.scan(out) == []
    finally:
        _restore_allowlist()


def test_run_time_resolved_provider_id_for_a_named_recipient_stays_ours() -> None:
    """The provider id a recipient's own profile fetch resolved THIS RUN is
    ours, not a stranger's -- `allowlist.note_resolved_provider_id` records
    it and `recipient_for` finds it, which is what keeps our own fixtures
    legible (`<ours:nairon-luka>`) instead of anonymised. Runs against the
    REAL allowlist module, unpatched, because the registry is part of its
    real behaviour."""
    from tools.linkedin.probe import allowlist as real_allowlist

    real_allowlist.reset_resolved_provider_ids()
    try:
        recipient = real_allowlist.RECIPIENTS[0]
        provider_id = "ACoAAresolvedatruntime01"
        # Before it is resolved, it is a stranger's id (rule 3's pseudonym).
        before = sanitise.sanitise({"invited_user_id": provider_id})
        assert before["invited_user_id"] == "<redacted:invited_user_id>"

        real_allowlist.note_resolved_provider_id(recipient.public_identifier, provider_id)
        after = sanitise.sanitise({"invited_user_id": provider_id})
        assert after["invited_user_id"] == f"<ours:{recipient.label}>"

        # A provider id claimed for someone NOT on the allow-list is ignored
        # outright -- this registry is a lookup table, never a back door.
        real_allowlist.note_resolved_provider_id("not-a-recipient", "ACoAAnotours000000001")
        assert "ACoAAnotours000000001" not in real_allowlist.RESOLVED_PROVIDER_IDS
    finally:
        real_allowlist.reset_resolved_provider_ids()


def test_every_v1_identity_field_the_probe_can_meet_is_a_known_key() -> None:
    """A field name this file does not know is a field that reaches git
    history intact, so the v1 names are asserted as a set rather than left
    to whichever test happens to mention one."""
    required = {
        "invited_user", "invited_user_id", "invited_user_public_id",
        "invited_user_profile_picture_url", "member_id", "member_urn",
        "public_identifier", "first_name", "last_name", "headline",
        "profile_picture_url", "attendee_provider_id", "attendees_ids",
        "sender_id", "sender_urn",
    }
    missing = {k for k in required if k.lower() not in sanitise._PII_KEYS_LOWER}
    assert not missing, f"v1 identity fields not covered by PII_KEYS: {sorted(missing)}"
    assert "invitation_text" in sanitise.FREE_TEXT_KEYS


_TESTS = [
    test_key_sets_are_disjoint,
    test_secret_keys_redacted_case_insensitively,
    test_link_keys_redacted,
    test_pii_keys_redacted_generic_for_a_stranger,
    test_pii_key_own_identifier_becomes_pseudonym,
    test_provider_id_regex_redacted_as_pseudonym_for_a_stranger,
    test_urn_anywhere_redacted_even_outside_pii_keys,
    test_own_identifier_gets_ours_label_outside_pii_keys_too,
    test_two_occurrences_of_same_stranger_stay_linkable,
    test_preserved_fields_pass_through_untouched,
    test_free_text_probe_copy_kept_verbatim,
    test_free_text_non_probe_copy_redacted,
    test_free_text_key_holding_a_nested_object_recurses_instead_of_redacting,
    test_secret_substring_redacted_anywhere_regardless_of_key,
    test_idempotent_across_every_rule,
    test_sanitise_does_not_mutate_input,
    test_deeply_nested_structure,
    test_scan_clean_on_sanitised_output,
    test_scan_detects_surviving_secret_key,
    test_scan_detects_surviving_provider_id,
    test_scan_detects_raw_secret_substring,
    test_scan_ignores_already_sanitised_tokens,
    test_write_fixture_happy_path,
    test_write_fixture_appends_json_extension,
    test_write_fixture_rejects_path_separator_and_writes_nothing,
    test_write_fixture_refuses_when_scan_finds_dirt_and_writes_nothing,
    test_write_fixture_never_touches_real_dir_by_default_signature,
    test_sanitise_is_fail_closed_when_allowlist_is_unavailable,
    test_against_the_real_allowlist_seat_and_probe_copy,
    test_pseudonym_deterministic,
    test_hosted_auth_body_url_redacted_object_preserved,
    test_live_account_shape_pii_redacted_structural_fields_preserved,
    test_relations_page_stranger_redacted_named_recipient_pseudonymised_repeat_id_linkable,
    test_messages_page_real_text_redacted_probe_message_text_kept,
    test_headers_secret_keys_redacted_rate_limit_and_retry_after_preserved,
    test_rfc7807_error_body_passes_through_unchanged,
    test_deeply_nested_and_url_embedded_secret_is_fully_redacted,
    test_write_fixture_refuses_when_a_secret_survives_sanitise_undetected_by_its_own_rules,
    test_idempotent_across_every_u2_fixture_row,
    test_v1_invitation_list_page_with_a_stranger_is_fully_scrubbed,
    test_media_licdn_url_is_redacted_under_any_key,
    test_v1_relations_page_flat_items_are_scrubbed_and_shape_kept,
    test_pii_key_holding_a_list_keeps_its_list_shape,
    test_run_time_resolved_provider_id_for_a_named_recipient_stays_ours,
    test_every_v1_identity_field_the_probe_can_meet_is_a_known_key,
]


def run() -> list[str]:
    """Executes every test in this file and returns the failures (empty
    means all passed). Used directly by U4's aggregator, which wants the
    list rather than a process exit code."""
    failures: list[str] = []
    for fn in _TESTS:
        try:
            fn()
        except AssertionError as e:
            failures.append(f"{fn.__name__}: {e}")
        except Exception as e:  # pragma: no cover - a bug in the test itself
            failures.append(f"{fn.__name__}: unexpected {type(e).__name__}: {e}")
        finally:
            _restore_allowlist()
    return failures


def main() -> int:
    failures = run()
    if failures:
        print(f"FAIL: {len(failures)} of {len(_TESTS)} sanitise test(s)", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    print(f"PASS: {len(_TESTS)} sanitise test(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
