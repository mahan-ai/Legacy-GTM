"""
Tests for `tools/linkedin/probe/taxonomy.py` (WPU3b unit "U3: the taxonomy
differ"). Runnable as `python3 -m tools.linkedin.probe.test_taxonomy`,
Python 3.14 standard library only — no pytest, matching this tool's plain
script-with-asserts convention (`tools/linkedin/test_reasons.py`,
`tools/linkedin/test_timezones.py`).

Every input here is a dict built inline or a fixture file written into a
`TemporaryDirectory` for the one check that needs `taxonomy.INFERRED_DIR` to
resolve to something on disk. Nothing under this file ever reads
`taxonomy.REAL_DIR` (which may be empty, partial, or point at real pinned
probe output depending on whether Mahan's throwaway seat has connected —
this test suite must pass identically in every one of those states) and
nothing under it writes anywhere.
"""
from __future__ import annotations

import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from tools.linkedin.probe import taxonomy as tx


@contextmanager
def _inferred_dir(files: dict[str, dict]) -> Iterator[Path]:
    """Point `tx.INFERRED_DIR` at a fresh `TemporaryDirectory` holding
    `files` (name -> JSON-able dict), for the duration of the `with` block,
    then restore it — so a test never depends on, or mutates, the repo's
    real `fixtures/unipile/` contents."""
    original = tx.INFERRED_DIR
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        for name, body in files.items():
            (tmp_path / name).write_text(__import__("json").dumps(body))
        tx.INFERRED_DIR = tmp_path
        try:
            yield tmp_path
        finally:
            tx.INFERRED_DIR = original


def _envelope(status: int, body: dict, headers: dict | None = None) -> dict:
    return {"status": status, "headers": headers or {}, "body": body, "_source": "test"}


def check_paths_of(passed: list[str]) -> None:
    # Underscore-prefixed keys are skipped at any depth.
    flat = tx.paths_of({"_secret": "nope", "kept": {"_also_secret": 1, "value": "x"}})
    assert "_secret" not in flat and "kept._also_secret" not in flat
    assert flat["kept.value"] == "str"
    passed.append("PASS: paths_of skips '_'-prefixed keys at every depth")

    # A dict container is recorded at its own path AND recursed into.
    flat = tx.paths_of({"meta": {"a": 1}})
    assert flat["meta"] == "dict"
    assert flat["meta.a"] == "int"
    passed.append("PASS: paths_of records a dict container's own path plus its children")

    # A list collapses every index to "[]"; a 1-item and a 20-item list of
    # the same shape produce an identical path SET.
    one_item = tx.paths_of({"items": [{"id": "a"}]})
    twenty_items = tx.paths_of({"items": [{"id": str(i)} for i in range(20)]})
    assert set(one_item) == set(twenty_items) == {"items", "items[]", "items[].id"}
    assert one_item["items"] == "list" and one_item["items[].id"] == "str"
    passed.append("PASS: paths_of collapses list indices to '[]', count-invariant")

    # An empty list is still recorded as a list at its own path, with no
    # child paths (nothing to recurse into).
    empty = tx.paths_of({"items": []})
    assert empty == {"items": "list"}
    passed.append("PASS: paths_of records an empty list as 'list' with no children")

    # Envelope reading: only 'status', 'headers' and 'body' ever surface at
    # the top level of a real fixture envelope, because everything else is
    # '_'-prefixed provenance.
    envelope = _envelope(200, {"ok": True}, {"x-request-id": "abc"})
    envelope["_captured"] = "2026-09-18"
    flat = tx.paths_of(envelope)
    assert set(flat) == {"status", "headers", "headers.x-request-id", "body", "body.ok"}
    passed.append("PASS: paths_of reads only status/headers/body off a fixture envelope")


def check_diff_fixture_missing_and_type(passed: list[str]) -> None:
    exp = tx.Expectation(
        key="k", inferred="i.json", real="r.json",
        must_have=("body.a", "body.b"), question=None,
    )
    inferred = _envelope(200, {"a": "x", "b": 1})
    real_missing_b = _envelope(200, {"a": "x"})
    diffs = tx.diff_fixture(exp, inferred, real_missing_b)
    missing = [d for d in diffs if d.kind == "missing"]
    assert len(missing) == 1 and missing[0].path == "body.b" and missing[0].severity == "blocker"
    passed.append("PASS: diff_fixture flags a missing must_have path as a blocker")

    real_wrong_type = _envelope(200, {"a": "x", "b": "not-an-int"})
    diffs = tx.diff_fixture(exp, inferred, real_wrong_type)
    type_diffs = [d for d in diffs if d.kind == "type"]
    assert len(type_diffs) == 1
    assert type_diffs[0].path == "body.b"
    assert type_diffs[0].inferred == "int" and type_diffs[0].real == "str"
    assert type_diffs[0].severity == "blocker"
    passed.append("PASS: diff_fixture flags a must_have type mismatch as a blocker")


def check_diff_fixture_empty_items_page_is_inconclusive_not_a_blocker(passed: list[str]) -> None:
    """Regression lock, review finding 2026-09-18 ("an empty items page is
    read as positive evidence that fields are absent"): a must_have
    per-item path (`"body.items[].id"`) absent from a real page whose
    `body.items` IS present but has ZERO items must be `informational`,
    never `blocker` -- there is nothing on the page to check that path
    against, one way or the other. A must_have path whose enclosing list
    is absent ENTIRELY (never returned at all) is unaffected and still a
    genuine blocker, proving this is narrowly about emptiness, not about
    weakening every per-item check."""
    exp = next(e for e in tx.EXPECTATIONS if e.key == "relations")

    real_empty_items = _envelope(200, {"items": [], "cursor": None})
    diffs = tx.diff_fixture(exp, None, real_empty_items)
    by_path = {d.path: d for d in diffs}
    for path in ("body.items[].member_id", "body.items[].created_at",
                 "body.items[].public_identifier"):
        assert by_path[path].kind == "missing", (path, by_path[path])
        assert by_path[path].severity == "informational", (path, by_path[path])
    passed.append("PASS: diff_fixture marks a must_have per-item path informational (not "
                   "blocker) against a real page whose items list is present but empty")

    real_no_items_key = _envelope(200, {"cursor": None})
    diffs2 = tx.diff_fixture(exp, None, real_no_items_key)
    by_path2 = {d.path: d for d in diffs2}
    assert by_path2["body.items"].severity == "blocker"
    assert by_path2["body.items[].member_id"].severity == "blocker"
    passed.append("PASS: diff_fixture still flags every must_have path blocker when the real "
                   "body never carries an items list at all (list absent, not merely empty)")


def check_diff_fixture_status_and_vocabulary(passed: list[str]) -> None:
    # `body.type` (the Account type enum), not `body.status`: a v1 account
    # has no top-level `status` at all -- it carries status per source, at
    # `body.sources[].status`, which is where CLOSED_VOCAB names it now.
    exp = tx.Expectation(
        key="account_get", inferred="i.json", real="r.json",
        must_have=("body.type",), question=None,
    )
    inferred = _envelope(200, {"type": "LINKEDIN"})
    real_404 = _envelope(404, {"type": "LINKEDIN"})
    diffs = tx.diff_fixture(exp, inferred, real_404)
    status_diffs = [d for d in diffs if d.kind == "status"]
    assert len(status_diffs) == 1 and status_diffs[0].severity == "major"
    passed.append("PASS: diff_fixture flags a differing HTTP status as major")

    # "running" is the v2-era ACCOUNT status word -- outside v1's account
    # TYPE enum entirely, so a body carrying it here is a real violation.
    real_bad_vocab = _envelope(200, {"type": "running"})
    diffs = tx.diff_fixture(exp, inferred, real_bad_vocab)
    vocab_diffs = [d for d in diffs if d.kind == "vocabulary"]
    assert len(vocab_diffs) == 1
    assert vocab_diffs[0].severity == "blocker"
    assert vocab_diffs[0].real == "running"
    assert vocab_diffs[0].basis == "reference", "the account type enum is documented, not inferred"
    # A vocabulary violation is str-vs-str, so it must not ALSO fire as a
    # type mismatch on the same path.
    assert not any(d.kind == "type" and d.path == "body.type" for d in diffs)
    passed.append("PASS: diff_fixture flags a closed-vocabulary violation as a blocker, once, "
                   "stamped basis=reference")

    real_good_vocab = _envelope(200, {"type": "WHATSAPP"})
    diffs = tx.diff_fixture(exp, inferred, real_good_vocab)
    assert not any(d.kind == "vocabulary" for d in diffs)
    passed.append("PASS: diff_fixture accepts a real value inside the closed vocabulary")

    # The per-source status vocabulary, on the path a v1 account actually
    # carries it -- OK/STOPPED/ERROR/CREDENTIALS/PERMISSIONS/CONNECTING.
    sources_exp = tx.Expectation(
        key="account_get", inferred="", real="r.json",
        must_have=("body.sources[].status",), question=None,
    )
    good = _envelope(200, {"sources": [{"id": "s1", "status": "CREDENTIALS"}]})
    assert not [d for d in tx.diff_fixture(sources_exp, None, good) if d.kind == "vocabulary"]
    bad = _envelope(200, {"sources": [{"id": "s1", "status": "running"}]})
    bad_diffs = [d for d in tx.diff_fixture(sources_exp, None, bad) if d.kind == "vocabulary"]
    assert len(bad_diffs) == 1 and bad_diffs[0].real == "running", bad_diffs
    passed.append("PASS: sources[].status accepts every v1 source-status word (CREDENTIALS "
                   "included) and rejects a v2-era account-status word")


def check_diff_fixture_extras(passed: list[str]) -> None:
    exp = tx.Expectation(
        key="k", inferred="i.json", real="r.json",
        must_have=("body.a",), question=None,
    )
    inferred = _envelope(200, {"a": "x", "assumed_only": "gone-in-reality"})
    real = _envelope(200, {"a": "x", "real_only": "never-inferred"})
    diffs = tx.diff_fixture(exp, inferred, real)

    minor = [d for d in diffs if d.severity == "minor"]
    assert len(minor) == 1 and minor[0].kind == "extra" and minor[0].path == "body.assumed_only"
    passed.append("PASS: an inferred-only field absent from real is a minor 'extra'")

    informational = [d for d in diffs if d.severity == "informational"]
    assert len(informational) == 1
    assert informational[0].kind == "extra" and informational[0].path == "body.real_only"
    passed.append("PASS: a real-only field absent from inferred is an informational 'extra'")

    # No inferred fixture at all: only must_have rules apply, no extras.
    diffs_no_inferred = tx.diff_fixture(exp, None, real)
    assert all(d.kind in ("missing", "type", "vocabulary") for d in diffs_no_inferred)
    assert not diffs_no_inferred  # 'a' is present with a matching real type, nothing to flag
    passed.append("PASS: with no inferred fixture, diff_fixture only checks must_have paths")


def check_run_taxonomy(passed: list[str]) -> None:
    with _inferred_dir({"i.json": _envelope(200, {"a": "x", "b": 1})}):
        exp = tx.Expectation(
            key="only_exp", inferred="i.json", real="r.json",
            must_have=("body.a",), question=None,
        )
        original_expectations = tx.EXPECTATIONS
        tx.EXPECTATIONS = (exp,)
        try:
            # Present: diffs computed against the temp-dir inferred fixture.
            # 'a' (the must_have path) matches in type; 'b' is an inferred
            # extra the real body omits, so exactly one minor 'extra' diff
            # comes back — proof run_taxonomy actually loaded i.json from
            # the (monkeypatched) INFERRED_DIR rather than comparing nothing.
            present = {"only_exp": _envelope(200, {"a": "different-type-please"})}
            diffs, missing = tx.run_taxonomy(present)
            assert missing == []
            assert len(diffs) == 1 and diffs[0].kind == "extra" and diffs[0].path == "body.b"
            passed.append("PASS: run_taxonomy diffs a present key against its loaded inferred fixture")

            # Absent: reported as missing, never compared against a stand-in.
            diffs, missing = tx.run_taxonomy({})
            assert missing == ["only_exp"] and diffs == []
            passed.append("PASS: run_taxonomy reports an absent real fixture as missing, not a diff")
        finally:
            tx.EXPECTATIONS = original_expectations

    # A real EXPECTATIONS row with real == "" (rate_limits) is never
    # reported missing and never diffed, however 'present' is populated.
    diffs, missing = tx.run_taxonomy({})
    assert "rate_limits" not in missing
    assert not any(d.key == "rate_limits" for d in diffs)
    passed.append("PASS: run_taxonomy skips a no-dedicated-fixture row (rate_limits) entirely")


def check_answers(passed: list[str]) -> None:
    empty = tx.answers([], {})
    assert set(empty) == {"Q5", "Q7", "Q10", "Q14"}
    assert all(a.startswith("still open:") for a in empty.values())
    passed.append("PASS: answers() with nothing pinned yet answers every question 'still open', never a guess")

    present = {
        "invite_ok": _envelope(200, {"invitation_id": "inv_1", "usage": 90}),
        "invites_sent": _envelope(200, {"items": [], "cursor": "cur_1"}),
        "profile": _envelope(200, {"provider_id": "p1", "member_urn": "urn:li:member:1"}),
        "relations": _envelope(200, {"items": [{"user": {"id": "u1"}}], "cursor": None}),
    }
    qa = tx.answers([], present)
    assert "usage=90" in qa["Q5"] and qa["Q5"].startswith("Yes")
    assert "cursor" in qa["Q7"] and qa["Q7"].startswith("Yes")
    assert "present" in qa["Q14"]
    passed.append("PASS: answers() reports positive evidence, citing the fixture, when it exists")

    present_no_usage = {"invite_ok": _envelope(200, {"invitation_id": "inv_1"})}
    qa = tx.answers([], present_no_usage)
    assert qa["Q5"].startswith("still open:") and "no `usage` field" in qa["Q5"]
    passed.append("PASS: answers() reports an inconclusive Q5 as still open, not a false negative")

    present_with_headers = {
        "invite_ok": _envelope(200, {"invitation_id": "inv_1"}, {"x-ratelimit-remaining": "3"}),
    }
    qa = tx.answers([], present_with_headers)
    assert qa["Q10"].startswith("Yes") and "x-ratelimit-remaining" in qa["Q10"]
    passed.append("PASS: answers() finds Q10's rate-limit evidence in any present fixture's headers")


def check_diff_to_dict(passed: list[str]) -> None:
    diff = tx.Diff(
        key="k", kind="missing", path="body.a", inferred="str", real="absent",
        severity="blocker", action="fix it",
    )
    as_dict = diff.to_dict()
    assert as_dict == {
        "key": "k", "kind": "missing", "path": "body.a", "inferred": "str",
        "real": "absent", "severity": "blocker", "action": "fix it",
        # Defaults to the reference when not stated: a Diff hand-authored by
        # a caller is a statement about the documented contract unless it
        # says otherwise.
        "basis": "reference",
    }
    inferred_diff = tx.Diff(
        key="k", kind="missing", path="body.a", inferred="str", real="absent",
        severity="major", action="fix it", basis="inferred",
    )
    assert inferred_diff.to_dict()["basis"] == "inferred"
    passed.append("PASS: Diff.to_dict() round-trips every field, basis included (default "
                   "'reference')")


def check_expectations_shape(passed: list[str]) -> None:
    keys = [exp.key for exp in tx.EXPECTATIONS]
    assert len(keys) == len(set(keys)), "duplicate Expectation.key"
    assert {"accounts_list", "account_get", "profile", "relations", "invites_sent",
            "invite_ok", "start_chat", "send_message", "chats", "chat_messages",
            "webhooks", "rate_limits"} <= set(keys)
    rate_limits = next(exp for exp in tx.EXPECTATIONS if exp.key == "rate_limits")
    assert rate_limits.inferred == "" and rate_limits.real == ""
    assert rate_limits.question == "Q10"
    passed.append("PASS: EXPECTATIONS has unique keys and the documented minimum rows")


def check_expectations_encode_the_v1_shapes_not_the_v2_ones(passed: list[str]) -> None:
    """Regression lock, run 23: the expected side of every comparison must
    be a Unipile **v1** response shape.

    Three properties, each one a thing the v2 table got wrong:

    1. every list/object row names its v1 `object` type in CLOSED_VOCAB
       (`UserRelationsList`, `InvitationList`, `UserProfile`, `ChatList`,
       `MessageList`, `UserInvitationSent`, `ChatStarted`, `MessageSent`) —
       so "did we get the v1 shape at all" is a mechanical check;
    2. no `must_have` path nests a person under a `user` object — v1's
       relation and invitation items are FLAT;
    3. no `must_have` path asks for a field v1 does not have
       (`items[].type` on a sent-invitations page, `member_urn` on a
       profile, a top-level `status` on an account).
    """
    expected_objects = {
        "accounts_list": "AccountList", "account_get": "Account",
        "profile": "UserProfile", "relations": "UserRelationsList",
        "invites_sent": "InvitationList", "invite_ok": "UserInvitationSent",
        "start_chat": "ChatStarted", "send_message": "MessageSent",
        "chats": "ChatList", "chat_messages": "MessageList", "webhooks": "WebhookList",
    }
    for key, obj in expected_objects.items():
        exp = next(e for e in tx.EXPECTATIONS if e.key == key)
        assert "body.object" in exp.must_have, key
        assert tx.CLOSED_VOCAB[(key, "body.object")] == frozenset({obj}), key
    passed.append("PASS: every Expectation pins its v1 `object` type name as a closed vocabulary "
                   "-- the wrong API's shape cannot pass silently")

    for exp in tx.EXPECTATIONS:
        for path in exp.must_have:
            assert ".user." not in path, (exp.key, path, "v1 items are flat, not nested")
    assert "body.items[].type" not in _BY_KEY_MUST_HAVE("invites_sent")
    assert "body.member_urn" not in _BY_KEY_MUST_HAVE("profile")
    assert "body.status" not in _BY_KEY_MUST_HAVE("account_get")
    assert "body.is_locked" not in _BY_KEY_MUST_HAVE("account_get")
    passed.append("PASS: no must_have path carries a v2-only shape -- no nested `user` object, "
                   "no InvitationSent.type, no profile member_urn, no top-level account status")

    # v1's message_type enum carries three values the v2 set never had.
    message_types = tx.CLOSED_VOCAB[("chat_messages", "body.items[].message_type")]
    assert {"STORY_MENTION", "STORY_REPLY", "CONTACT"} <= message_types, message_types
    passed.append("PASS: Message.message_type's closed vocabulary is v1's nine values, not the "
                   "v2 six")


def _BY_KEY_MUST_HAVE(key: str) -> tuple:
    return next(e for e in tx.EXPECTATIONS if e.key == key).must_have


def check_inferred_paths_are_a_subset_of_must_have(passed: list[str]) -> None:
    """`inferred_paths` exists to STAMP a `must_have` path, never to add a
    check of its own -- a path named there but not in `must_have` would be
    silently unchecked while looking like it was covered."""
    for exp in tx.EXPECTATIONS:
        extra = set(exp.inferred_paths) - set(exp.must_have)
        assert not extra, (exp.key, sorted(extra))
    # And the ones that ARE there are the reference's own open questions.
    assert "body.usage" in _BY_KEY_MUST_HAVE("invite_ok")
    assert "body.usage" in next(e for e in tx.EXPECTATIONS if e.key == "invite_ok").inferred_paths
    assert "body.network_distance" in next(
        e for e in tx.EXPECTATIONS if e.key == "profile").inferred_paths
    passed.append("PASS: every inferred_paths entry is also a must_have path (a stamp, never an "
                   "extra check), and the documented-optional fields are the ones stamped")


def check_account_get_live_shape_diff(passed: list[str]) -> None:
    """The v1 account shape vs WPU3's invented v2-era fixture.

    This used to assert the OPPOSITE: that `status`, `is_locked`,
    `metadata.products_connection_status` and `auto_proxy_country` were
    `must_have` paths the live body was missing, four blockers. They were
    never Unipile v1 fields at all — they came from `convex/unipile.ts`'s
    v2-era `UnipileAccount` type, and run 23 settled it. The expectation
    table is now the v1 reference's own `Account` schema, so the live shape
    SATISFIES it; the four v2-era fields survive only as `extra`/`minor`
    diffs off the inferred fixture, which is exactly the re-estimate input
    WPU4/WPU5/WPU9 need: "the account fields you were sized against do not
    exist; here is what does."
    """
    exp = next(e for e in tx.EXPECTATIONS if e.key == "account_get")
    inferred = tx._load_inferred(exp)
    real = _envelope(200, {
        "object": "Account", "name": "<redacted:name>", "type": "LINKEDIN",
        "created_at": "2026-09-18T00:00:00.000Z", "id": "acct_live_1", "groups": [],
        "sources": [{"id": "src_1", "status": "OK"}],
        "connection_params": {"im": {
            "id": "<redacted:id>", "publicIdentifier": "<ours:mahan-throwaway>",
            "username": "<redacted:username>", "connection_method": "credentials",
            "organizations": [{"name": "<redacted:name>", "mailbox_urn": "<redacted:mailbox_urn>",
                                "organization_urn": "<redacted:organization_urn>",
                                "messaging_enabled": True}],
            "proxy": {"country": "ae"},
        }},
    })
    diffs = tx.diff_fixture(exp, inferred, real)
    by_path = {d.path: d for d in diffs}

    blockers = [d for d in diffs if d.severity == "blocker"]
    assert not blockers, blockers
    for path in exp.must_have:
        assert path not in by_path or by_path[path].kind != "missing", (path, by_path.get(path))
    passed.append("PASS: account_get vs the live v1 shape -- every must_have path taken from "
                   "Unipile's v1 Account schema is satisfied, zero blockers")

    # The four v2-era fields the OLD expectation demanded are now visible
    # only as what they always were: assumptions the inferred fixture made
    # that reality does not share.
    for path in ("body.status", "body.is_locked",
                 "body.metadata.products_connection_status", "body.auto_proxy_country"):
        assert by_path[path].kind == "extra", (path, by_path[path])
        assert by_path[path].severity == "minor", (path, by_path[path])
    passed.append("PASS: account_get vs the live v1 shape -- status/is_locked/"
                   "metadata.products_connection_status/auto_proxy_country are minor 'extra' "
                   "diffs (inferred-only), not blockers: they were never v1 fields")

    # sources[].status IS the v1 status field, and it is now checked against
    # its own documented enum rather than shrugged off as an unmodeled extra.
    assert ("account_get", "body.sources[].status") in tx.CLOSED_VOCAB
    assert "body.sources[].status" in exp.must_have
    assert "OK" in tx.CLOSED_VOCAB[("account_get", "body.sources[].status")]
    passed.append("PASS: account_get -- sources[].status is a must_have path with its own closed "
                   "v1 vocabulary, the field a real account actually carries status on")

    # The seat pin's own read is expected but flagged as OUR inference: the
    # reference says connection_params varies by account type and documents
    # no LinkedIn sub-shape.
    assert "body.connection_params.im.publicIdentifier" in exp.inferred_paths
    missing_seat_path = tx.diff_fixture(exp, None, _envelope(200, {
        "object": "Account", "name": "n", "type": "LINKEDIN", "created_at": "t",
        "id": "a", "groups": [], "sources": [{"id": "s", "status": "OK"}],
        "connection_params": {},
    }))
    seat_diff = next(d for d in missing_seat_path
                     if d.path == "body.connection_params.im.publicIdentifier")
    assert seat_diff.severity == "major" and seat_diff.basis == "inferred", seat_diff
    assert "never promised" in seat_diff.action
    passed.append("PASS: a missing INFERRED path (connection_params.im.publicIdentifier) is "
                   "major/basis=inferred, not a blocker -- the reference never promised it")


def check_relations_q14_absent_then_present_never_hardcoded(passed: list[str]) -> None:
    # U3 fixture row: inferred relations_page.json vs a real relations page
    # with no member_urn anywhere -> Q14 answered "absent on v1"; the mirror
    # row WITH member_urn present -> "present" -- proving the differ reads
    # the real fixture rather than assuming an answer either way.
    #
    # The v1 item is FLAT: `items[].member_urn`, not `items[].user.member_urn`
    # (there is no `user` object on a v1 UserRelation at all). Both rows use
    # the real shape, so a regression back to the v2 path would answer
    # "absent" on BOTH and fail the `q_absent != q_present` assertion below.
    absent = {"relations": _envelope(200, {
        "items": [{"object": "UserRelation", "member_id": "m1", "created_at": 1}],
        "cursor": None,
    })}
    present = {"relations": _envelope(200, {
        "items": [{"object": "UserRelation", "member_id": "m1", "created_at": 1,
                    "member_urn": "urn:li:member:1"}],
        "cursor": None,
    })}
    q_absent = tx.answers([], absent)["Q14"]
    q_present = tx.answers([], present)["Q14"]
    assert "absent on v1 relation items" in q_absent, q_absent
    assert "present on v1 relation items" in q_present, q_present
    assert q_absent != q_present
    passed.append("PASS: Q14 on a real relations page reads absent/present from the fixture "
                   "itself (mirror rows), never a hardcoded answer either way")


def check_relations_q14_empty_page_is_inconclusive_never_a_false_absent(passed: list[str]) -> None:
    """Regression lock, review finding 2026-09-18 ("an empty items page is
    read as positive evidence that fields are absent"): a real relations
    page with ZERO items has nothing to check `member_urn` against --
    Q14 must call that inconclusive, never a false 'absent'."""
    empty = {"relations": _envelope(200, {"items": [], "cursor": None})}
    q = tx.answers([], empty)["Q14"]
    assert "inconclusive on v1 relation items" in q, q
    assert "absent on v1 relation items" not in q, q
    passed.append("PASS: Q14 calls a real relations page with zero items inconclusive on v1 "
                   "relation items, never a false absent")


def check_invites_sent_q7_two_distinct_answers(passed: list[str]) -> None:
    # U3 fixture row: inferred invites_sent_page.json vs a real sent list
    # carrying "cursor": null (Yes, field present) vs a POPULATED page
    # with no cursor key at all but an offset echo (a confident No) ->
    # two distinct Q7 answers.
    #
    # Review fix, 2026-09-18 ("an empty items page is read as positive
    # evidence that fields are absent"): the old version of this check used
    # `{"items": [], "offset": 20}` for the "No" row -- an EMPTY page with
    # no cursor key, which is exactly the unsound inference the finding
    # flagged (an empty/final page commonly omits a cursor even on a route
    # that supports one). `check_invites_sent_q7_empty_page_is_inconclusive_
    # never_a_confident_no` below locks that empty-page shape to "still
    # open"; this check now proves a confident "No" only from a POPULATED
    # page that still carries no cursor key, real evidence rather than an
    # artifact of the page being empty.
    with_null_cursor = {"invites_sent": _envelope(200, {"items": [], "cursor": None})}
    populated_without_cursor_key = {"invites_sent": _envelope(200, {
        "items": [{"id": "req1"}], "offset": 20,
    })}
    q_null = tx.answers([], with_null_cursor)["Q7"]
    q_missing = tx.answers([], populated_without_cursor_key)["Q7"]
    assert q_null.startswith("Yes") and "cursor" in q_null
    assert q_missing.startswith("No") and "no `cursor` field" in q_missing
    assert q_null != q_missing
    passed.append("PASS: Q7 distinguishes an explicit cursor:null page (Yes, field present) "
                   "from a POPULATED page with no cursor key at all but an offset echo (a "
                   "confident No), two different answers from two real shapes")


def check_invites_sent_q7_empty_page_is_inconclusive_never_a_confident_no(passed: list[str]) -> None:
    """Regression lock, review finding 2026-09-18 ("an empty items page is
    read as positive evidence that fields are absent"): a page with ZERO
    items and no `cursor` key must answer 'still open', never a confident
    'No' -- an empty/final page routinely omits `cursor` even on a route
    that supports pagination elsewhere, so this one shape cannot settle
    whether the route paginates at all."""
    empty_no_cursor_key = {"invites_sent": _envelope(200, {"items": [], "offset": 20})}
    q = tx.answers([], empty_no_cursor_key)["Q7"]
    assert q.startswith("still open:"), q
    assert "zero items" in q, q
    assert not q.startswith("No"), q
    passed.append("PASS: Q7 on an empty sent-invitations page with no cursor key answers still "
                   "open, never a confident No manufactured from an empty page")


def check_invite_ok_q5_usage_present_vs_absent(passed: list[str]) -> None:
    # U3 fixture row: inferred invite_ok.json vs a real invite response with
    # "usage": 50 and, separately, without a usage key -> Q5 answered
    # "populates" / "did not populate on this send; a missing field means
    # no landing crossed, never zero".
    with_usage = {"invite_ok": _envelope(200, {"invitation_id": "inv1", "usage": 50})}
    without_usage = {"invite_ok": _envelope(200, {"invitation_id": "inv1"})}
    q_with = tx.answers([], with_usage)["Q5"]
    q_without = tx.answers([], without_usage)["Q5"]
    assert q_with.startswith("Yes") and "usage=50" in q_with
    assert q_without.startswith("still open:") and "no `usage` field" in q_without
    passed.append("PASS: Q5 reports usage=50 as positive evidence it populates on this send, "
                   "and a response with no usage key as still open -- never a false zero")


def check_expectation_missing_from_present_lands_in_missing_keys_not_diffed(passed: list[str]) -> None:
    # U3 fixture row: an expectation whose real fixture is absent -> returned
    # in missing_keys, never diffed against a stand-in.
    diffs, missing = tx.run_taxonomy({})
    assert "account_get" in missing
    assert "relations" in missing
    assert not any(d.key == "account_get" for d in diffs)
    assert not any(d.key == "relations" for d in diffs)
    passed.append("PASS: run_taxonomy with nothing pinned reports every real-fixture "
                   "Expectation as missing, never diffed against a stand-in")


def run() -> list[str]:
    """Every check in this file, run in order. Returns one 'PASS: ...'
    label per check that passed; a failing `assert` raises `AssertionError`
    and stops the run right there, exactly as `test_reasons.py` and
    `test_timezones.py` already do it."""
    passed: list[str] = []
    check_paths_of(passed)
    check_diff_fixture_missing_and_type(passed)
    check_diff_fixture_empty_items_page_is_inconclusive_not_a_blocker(passed)
    check_diff_fixture_status_and_vocabulary(passed)
    check_diff_fixture_extras(passed)
    check_run_taxonomy(passed)
    check_answers(passed)
    check_diff_to_dict(passed)
    check_expectations_shape(passed)
    check_expectations_encode_the_v1_shapes_not_the_v2_ones(passed)
    check_inferred_paths_are_a_subset_of_must_have(passed)
    check_account_get_live_shape_diff(passed)
    check_relations_q14_absent_then_present_never_hardcoded(passed)
    check_relations_q14_empty_page_is_inconclusive_never_a_false_absent(passed)
    check_invites_sent_q7_two_distinct_answers(passed)
    check_invites_sent_q7_empty_page_is_inconclusive_never_a_confident_no(passed)
    check_invite_ok_q5_usage_present_vs_absent(passed)
    check_expectation_missing_from_present_lands_in_missing_keys_not_diffed(passed)
    return passed


def main() -> int:
    try:
        passed = run()
    except AssertionError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    for line in passed:
        print(line)
    print(f"PASS: {len(passed)} check(s) in test_taxonomy.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
