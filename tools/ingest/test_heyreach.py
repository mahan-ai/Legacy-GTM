"""
Tests for WPL1's `heyreach.py` — the whole `SendingProvider` surface against
HeyReach, plus the sequence-tree builder/reader that is this package's real
design work. Fixtures only, from `tools/ingest/fixtures/heyreach/`. No test
in this module may reach a live vendor: every provider here is either built
keyless (`api_key=""`, which by contract never falls back to
`HEYREACH_API_KEY` in the environment) or built with `_request` replaced by
a fixture-backed stub before it is ever called with a real-looking key.

Harness shape copied from `test_smartlead.py` (itself copied from
`test_provider.py`): a module-level `check(label, got, want)` collecting
into a `FAILURES` list, `FIXTURES_DIR`/`fx()`, a `_router(mapping)` stub, a
`_clean_heyreach_env()` context manager, a `TESTS` tuple, and `main()` that
returns 1 if anything failed.

    python3 -m tools.ingest.test_heyreach

This unit (U2 of WPL1) owns this file and `tools/ingest/fixtures/heyreach/`
only. It does NOT own, and never edits, `heyreach.py` — that is U1's file,
built in parallel against the same contract this module pins. Every name
imported below (`HeyReachProvider`, `LinkedInSequence`, `build_sequence_tree`,
`to_heyreach_delays`, etc.) is the CONTRACT, worked out from
`context/process/11-linkedin-heyreach.md`, `context/process/decisions.md`'s
2026-09-16 18:16/18:26/18:29 entries, and
`context/research/heyreach-api-2026-09-16.md` (especially section 9's
Protocol mapping table). If `heyreach.py` disagrees with a name or shape
here, that is a mismatch to report to the orchestrator, never something this
file's tests should be loosened to paper over.
"""
from __future__ import annotations

import contextlib
import glob
import inspect
import io
import json
import os
import sys
import urllib.error
import urllib.request

from . import provider
from .provider import Account, Campaign, Event, SendingProvider, Step, Variant
from . import events as events_mod
from . import heyreach
from .heyreach import (
    HEYREACH_BASE,
    HEYREACH_RATE_LIMIT_PER_MIN,
    LEAD_BATCH_MAX,
    CONNECTION_NOTE_MAX,
    HEYREACH_UNSUBSCRIBE_SUPPORTED,
    HEYREACH_EVENTS,
    HEYREACH_IGNORED,
    HEYREACH_EVENT_ALIASES,
    HeyReachError,
    HeyReachProvider,
    HeyReachCreateIncomplete,
    HeyReachSequenceMismatch,
    LinkedInSequence,
    redact,
    status_word,
    to_heyreach_delays,
    from_heyreach_delays,
    to_heyreach_tokens,
    from_heyreach_tokens,
    build_sequence_tree,
    read_sequence_tree,
    sequence_from_steps,
    steps_from_sequence,
    lead_payload,
    assemble_campaign,
    route_patch,
    to_event,
    _flatten_for_compare,
)

FAILURES: list[str] = []


def check(label: str, got, want) -> None:
    if got != want:
        FAILURES.append(f"{label}\n     got  {got!r}\n     want {want!r}")


# ---------------------------------------------------------------- env isolation

@contextlib.contextmanager
def _clean_heyreach_env():
    """Clear HEYREACH_API_KEY / HEYREACH_RATE_LIMIT_PER_MIN from the
    environment for the duration, restoring whatever was there (or its
    absence) afterward — the same isolation `test_smartlead._clean_smartlead_env`
    gives its module, so a shell that has sourced `.env` can never turn a
    keyless test into a live call."""
    keys = ("HEYREACH_API_KEY", "HEYREACH_RATE_LIMIT_PER_MIN")
    had = {k: k in os.environ for k in keys}
    saved = {k: os.environ.get(k) for k in keys}
    for k in keys:
        os.environ.pop(k, None)
    try:
        yield
    finally:
        for k in keys:
            if had[k]:
                os.environ[k] = saved[k]
            else:
                os.environ.pop(k, None)


# ---------------------------------------------------------------- fixtures

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures", "heyreach")


def fx(name: str):
    with open(os.path.join(FIXTURES_DIR, name)) as f:
        return json.load(f)


def _router(mapping: dict[tuple[str, str], object]):
    """A `_request(method, path, body=None, params=None)` stub that matches
    on `(method, path)` prefix and returns the mapped fixture (a filename,
    loaded via `fx()`) or a literal value. Every call is recorded onto the
    returned callable's own `.calls` list so a test can assert against it."""
    calls: list[tuple[str, str, object, object]] = []

    def _request(method, path, body=None, params=None):
        calls.append((method, path, body, params))
        for (want_method, want_prefix), value in mapping.items():
            if method == want_method and path.startswith(want_prefix):
                return fx(value) if isinstance(value, str) else value
        raise AssertionError(f"_router: no route mapped for {method} {path}")

    _request.calls = calls
    return _request


def _no_call(*a, **k):
    raise AssertionError("this call must never reach _request")


# ------------------------------------------------------------------ 0. no-network guards

def test_no_network_guard():
    with _clean_heyreach_env():
        p = HeyReachProvider(api_key="", dry_run=True)
        p._request = _no_call
        check("keyless accounts()", p.accounts(), {})
        check("keyless campaigns()", p.campaigns(), [])
        check("keyless lead_cap(10) is always None", p.lead_cap(10), None)
        check("keyless campaigns_holding([...])", p.campaigns_holding(["https://x"]), {})
        check("keyless unsubscribe_lead", p.unsubscribe_lead("a@x.com"), False)


def test_api_key_never_falls_back_to_env_when_explicitly_empty():
    with _clean_heyreach_env():
        os.environ["HEYREACH_API_KEY"] = "real-looking-shell-key"
        p = HeyReachProvider(api_key="", dry_run=False)
        check("api_key='' stays '' even with HEYREACH_API_KEY set in the shell",
              p.api_key, "")
        p2 = HeyReachProvider(api_key=None, dry_run=False)
        check("api_key=None DOES fall back to the environment",
              p2.api_key, "real-looking-shell-key")


# ══════════════════════════════════════════════════════ 1-8. sequence tree (the heart)

CANONICAL_NOTE = ""
# "After" semantics (Step.delay_after_days = days to wait AFTER this step):
# request_delay_after_days=0 (accept -> message 1 immediately), message 1's
# own after-delay of 3 is the wait before message 2, message 2's own
# after-delay of 7 is the wait before message 3, and message 3 (the last)
# is always 0. Read together as one after-delays list this is [0,3,7,0] —
# exactly the canonical spec's own description — and matches
# `to_heyreach_delays([0,3,7,0]) == [0,0,3,7]` below one for one.
#
# Bodies carry OUR `{{token}}` spelling, never HeyReach's own single-brace
# `{token}` — a `Step`/`LinkedInSequence` is always in our vocabulary
# (copy_doc.py's LinkedIn parser hands this module `{{first_name}}` text
# byte-for-byte, no rename), and `build_sequence_tree`/`read_sequence_tree`
# are the only place the rewrite to/from HeyReach's syntax happens. The
# golden fixtures (`sequence_built_4step*.json`) are the WIRE shape and
# correctly carry the single-brace form — this is what proves the two
# sides actually convert, rather than merely surviving because both ends
# used HeyReach's spelling and the rewrite was a no-op.
CANONICAL_MESSAGES = (
    Step(delay_after_days=3, variants=(Variant(body="Message 1 body {{first_name}}"),)),
    Step(delay_after_days=7, variants=(Variant(body="Message 2 body {{first_name}}"),)),
    Step(delay_after_days=0, variants=(Variant(body="Message 3 body {{first_name}}"),)),
)


def _canonical_sequence() -> LinkedInSequence:
    return LinkedInSequence(note=CANONICAL_NOTE, request_delay_after_days=0,
                            messages=CANONICAL_MESSAGES, view_profile_on_no_accept=False)


def test_build_sequence_tree_golden_4step():
    tree = build_sequence_tree(_canonical_sequence())
    want = fx("sequence_built_4step.json")
    check("build_sequence_tree(canonical 4-step spec) == golden fixture byte-for-byte",
          tree, want)


def test_build_sequence_tree_note_lands_in_both_fields():
    note = "N" * 280  # a valid, real-length connection note (see CONNECTION_NOTE_MAX below)
    seq = LinkedInSequence(note=note, request_delay_after_days=0,
                           messages=CANONICAL_MESSAGES, view_profile_on_no_accept=False)
    tree = build_sequence_tree(seq)
    check("280-char note lands in payload.messages[0]",
          tree["payload"]["messages"][0], note)
    check("280-char note ALSO lands in payload.fallbackMessage",
          tree["payload"]["fallbackMessage"], note)


def test_build_sequence_tree_fallback_message_is_variable_free():
    # Confirmed finding: `fallbackMessage` used to be the IDENTICAL
    # templated text as `messages[0]` — so an unresolved variable (e.g.
    # `sender_first_name` when `_fill_sender_first_name` deliberately
    # leaves it unset) shipped as the literal `{token}` string with no
    # fallback able to save it. HeyReach's own live tree
    # (`fixtures/heyreach/campaign_sequence_502268.json`) shows the real
    # shape: `messages: ["Hey {FIRST_NAME}, thanks for connecting - message
    # one"]` vs `fallbackMessage: "Hey, thanks for connecting - message
    # one"` — token and its one leading space gone, nothing else changed.
    seq = LinkedInSequence(
        note="Hi {{first_name}}, let's connect",
        request_delay_after_days=0,
        messages=(Step(delay_after_days=0, variants=(
            Variant(body="Hey {{first_name}}, quick question - got a sec?"),
        )),),
        view_profile_on_no_accept=False,
    )
    tree = build_sequence_tree(seq)
    check("fallbackMessage is NOT the identical templated string",
          tree["payload"]["fallbackMessage"] == tree["payload"]["messages"][0], False)
    check("connection note: fallbackMessage strips the token + its leading space",
          tree["payload"]["fallbackMessage"], "Hi, let's connect")
    msg_payload = tree["conditionalNode"]["payload"]
    check("message: fallbackMessage strips the token + its leading space",
          msg_payload["fallbackMessage"], "Hey, quick question - got a sec?")
    check("messages[0] itself is UNCHANGED — still the real single-brace template",
          msg_payload["messages"][0], "Hey {first_name}, quick question - got a sec?")
    check("fallbackMessage never carries a stray brace",
          "{" in tree["payload"]["fallbackMessage"] or "{" in msg_payload["fallbackMessage"], False)


def test_build_sequence_tree_note_and_view_profile_matches_golden_fixture():
    note = "N" * 280
    seq = LinkedInSequence(note=note, request_delay_after_days=0,
                           messages=CANONICAL_MESSAGES, view_profile_on_no_accept=True)
    tree = build_sequence_tree(seq)
    want = fx("sequence_built_4step_note.json")
    check("build_sequence_tree(280-char note + view_profile_on_no_accept) == golden fixture byte-for-byte",
          tree, want)
    check("round trip: read_sequence_tree(golden fixture) recovers the exact spec",
          read_sequence_tree(want), seq)


def test_build_sequence_tree_refuses_an_oversized_note():
    check("a 280-char note is within CONNECTION_NOTE_MAX", CONNECTION_NOTE_MAX >= 280, True)
    too_long = "N" * (CONNECTION_NOTE_MAX + 1)
    seq = LinkedInSequence(note=too_long, request_delay_after_days=0,
                           messages=CANONICAL_MESSAGES, view_profile_on_no_accept=False)
    try:
        build_sequence_tree(seq)
        FAILURES.append(f"build_sequence_tree should refuse a {CONNECTION_NOTE_MAX + 1}-char note")
    except HeyReachError:
        pass


def test_sequence_tree_round_trip():
    cases = {
        "4-step": _canonical_sequence(),
        "1-message": LinkedInSequence(
            note="", request_delay_after_days=0,
            messages=(Step(delay_after_days=0, variants=(Variant(body="Only message"),)),),
            view_profile_on_no_accept=False,
        ),
        "view_profile_on_no_accept": LinkedInSequence(
            note="Nice to connect", request_delay_after_days=0,
            messages=CANONICAL_MESSAGES, view_profile_on_no_accept=True,
        ),
    }
    for label, seq in cases.items():
        got = read_sequence_tree(build_sequence_tree(seq))
        check(f"round trip [{label}]: read_sequence_tree(build_sequence_tree(seq)) == seq",
              got, seq)


def test_read_sequence_tree_on_live_branching_tree():
    tree = fx("campaign_sequence_502268.json")
    seq = read_sequence_tree(tree)
    check("read_sequence_tree returns a LinkedInSequence", isinstance(seq, LinkedInSequence), True)
    # The raw fixture's wire text is `{FIRST_NAME}` (HeyReach single-brace,
    # this campaign predates the repo's own convention) — read_sequence_tree
    # rewrites it to our own `{{FIRST_NAME}}` spelling on the way out,
    # symmetrically with build_sequence_tree's write-side rewrite, casing
    # preserved.
    check("messages are in order (2 messages, connection-request branch)",
          [m.variants[0].body for m in seq.messages],
          ["Hey {{FIRST_NAME}}, thanks for connecting - message one",
           "Following up - message two"])
    check("sub-day HOUR delay (3 HOUR before message 1) flattens to 0 days",
          seq.request_delay_after_days, 0)
    check("HOUR-vs-DAY: the 1-DAY gap before message 2 survives as message[0].delay_after_days",
          seq.messages[0].delay_after_days, 1)
    check("live sequence's note is empty (CONNECTION_REQUEST payload.messages[0] == '')",
          seq.note, "")
    # This real, historic tree's own root CONNECTION_REQUEST carries
    # `actionDelay: 0` — i.e. this campaign is live evidence of the exact
    # accept-check-wait bug ACCEPT_CHECK_DAYS now fixes going forward
    # (module docstring, "The accept-check delay bug"). `read_sequence_tree`
    # reports it honestly rather than silently defaulting it to 7.
    check("this live tree's own accept_wait_days really is 0 — the bug, not a guess",
          seq.accept_wait_days, 0)


def test_to_heyreach_delays_and_back():
    check("to_heyreach_delays([0,3,7,0]) == [0,0,3,7]",
          to_heyreach_delays([0, 3, 7, 0]), [0, 0, 3, 7])
    check("from_heyreach_delays([0,0,3,7]) == [0,3,7,0]",
          from_heyreach_delays([0, 0, 3, 7]), [0, 3, 7, 0])

    vectors = [[0], [5, 0], [0, 3, 7, 0], [3, 3, 3, 0], [1, 2, 3, 4, 0]]
    for after in vectors:
        before = to_heyreach_delays(after)
        check(f"round trip from_heyreach_delays(to_heyreach_delays({after})) == {after}",
              from_heyreach_delays(before), after)
    check("to_heyreach_delays([]) == []", to_heyreach_delays([]), [])
    check("from_heyreach_delays([]) == []", from_heyreach_delays([]), [])


def test_last_message_delay_always_zero_from_reader():
    got = read_sequence_tree(build_sequence_tree(_canonical_sequence()))
    check("last message's delay_after_days is 0 coming out of read_sequence_tree",
          got.messages[-1].delay_after_days, 0)

    live_seq = read_sequence_tree(fx("campaign_sequence_502268.json"))
    check("same rule holds on the live branching tree",
          live_seq.messages[-1].delay_after_days, 0)


def test_build_sequence_tree_refuses_multi_variant_message():
    bad_messages = (
        Step(delay_after_days=0, variants=(
            Variant(body="Variant A"), Variant(body="Variant B"),
        )),
    )
    seq = LinkedInSequence(note="", request_delay_after_days=0,
                           messages=bad_messages, view_profile_on_no_accept=False)
    try:
        build_sequence_tree(seq)
        FAILURES.append("build_sequence_tree should refuse a message Step with 2 live variants")
    except HeyReachError:
        pass

    # A second variant that is DISABLED must not trip the guard.
    ok_messages = (
        Step(delay_after_days=0, variants=(
            Variant(body="Variant A"), Variant(body="Variant B (disabled)", disabled=True),
        )),
    )
    seq_ok = LinkedInSequence(note="", request_delay_after_days=0,
                              messages=ok_messages, view_profile_on_no_accept=False)
    build_sequence_tree(seq_ok)  # must not raise


def test_token_rewrite_double_to_single_and_back():
    # PURE, direct unit test of the rewrite functions themselves — the
    # WPL3 contract's other half (copy_doc.py carries `{{token}}` text
    # byte-for-byte; this module is the ONLY place it becomes HeyReach's
    # `{token}` on write and back again on read).
    check("a doubled token rewrites to single-brace",
          to_heyreach_tokens("Hi {{first_name}}, re {{company_name}}"),
          "Hi {first_name}, re {company_name}")
    check("a single-brace token is left alone on write (already HeyReach's own spelling)",
          to_heyreach_tokens("Hi {first_name}"), "Hi {first_name}")
    check("plain text with no braces at all is untouched",
          to_heyreach_tokens("no tokens here"), "no tokens here")
    check("the inverse: single-brace rewrites back to doubled",
          from_heyreach_tokens("Hi {first_name}, re {company_name}"),
          "Hi {{first_name}}, re {{company_name}}")
    check("from_heyreach_tokens never double-wraps a token that's already doubled",
          from_heyreach_tokens("Hi {{first_name}}"), "Hi {{first_name}}")
    check("casing survives the round trip untouched",
          from_heyreach_tokens(to_heyreach_tokens("{{OUTREACH_HOOK}}")), "{{OUTREACH_HOOK}}")

    # End-to-end through the real write/read path: a step whose body is
    # our own `{{token}}` spelling (exactly what copy_doc.py would hand
    # this module) writes single-brace onto the wire and reads back
    # exactly as it went in.
    seq = LinkedInSequence(
        note="", request_delay_after_days=0,
        messages=(Step(delay_after_days=0,
                      variants=(Variant(body="Hi {{first_name}}, {{outreach_hook}}"),)),),
        view_profile_on_no_accept=False,
    )
    tree = build_sequence_tree(seq)
    check("build_sequence_tree writes single-brace onto the wire, not literal double braces",
          tree["conditionalNode"]["payload"]["messages"][0],
          "Hi {first_name}, {outreach_hook}")
    back = read_sequence_tree(tree)
    check("read_sequence_tree recovers the exact {{token}} spelling that went in",
          back.messages[0].variants[0].body, "Hi {{first_name}}, {{outreach_hook}}")


# ══════════════════════════════════════════════════════ accept-check wait

# HeyReach's help centre (context/research/linkedin-outreach-alternatives-
# 2026-09-17.md, "Two design bugs to fix regardless of vendor"): the root
# CONNECTION_REQUEST node's own `actionDelay` is also the wait before its
# conditional branch checks "was this accepted?" — a 1-day wait here (the
# `0` this module always wrote before this fix) pushes anyone who accepts
# even a moment later down the unconditional (not-accepted) branch and
# ends their sequence. These tests pin the fix: `ACCEPT_CHECK_DAYS = 7`
# default, a per-spec `accept_wait_days` override, refusal outside
# 1..30, and that the accept wait survives a build/read round trip
# WITHOUT being conflated with `request_delay_after_days` or any message
# delay.

def test_accept_wait_days_default_is_seven():
    check("ACCEPT_CHECK_DAYS is 7", heyreach.ACCEPT_CHECK_DAYS, 7)
    seq = _canonical_sequence()
    check("LinkedInSequence() defaults accept_wait_days to ACCEPT_CHECK_DAYS",
          seq.accept_wait_days, 7)
    tree = build_sequence_tree(seq)
    check("build_sequence_tree's root CONNECTION_REQUEST actionDelay is 7 "
          "by default, never 0",
          (tree["nodeType"], tree["actionDelay"]), ("CONNECTION_REQUEST", 7))


def test_accept_wait_days_override_ten():
    seq = LinkedInSequence(note=CANONICAL_NOTE, request_delay_after_days=0,
                           messages=CANONICAL_MESSAGES, accept_wait_days=10,
                           view_profile_on_no_accept=False)
    tree = build_sequence_tree(seq)
    check("an explicit accept_wait_days=10 lands on the root's own actionDelay",
          (tree["nodeType"], tree["actionDelay"]), ("CONNECTION_REQUEST", 10))
    # And it must not leak onto any other node's delay.
    first_message = tree["conditionalNode"]
    check("message 1's own actionDelay (request_delay_after_days) is untouched by "
          "the accept_wait_days override",
          first_message["actionDelay"], 0)


def test_accept_wait_days_out_of_range_refused():
    for bad in (0, -1, 31, 100):
        seq = LinkedInSequence(note=CANONICAL_NOTE, request_delay_after_days=0,
                               messages=CANONICAL_MESSAGES, accept_wait_days=bad,
                               view_profile_on_no_accept=False)
        try:
            build_sequence_tree(seq)
            FAILURES.append(f"build_sequence_tree should refuse accept_wait_days={bad}")
        except HeyReachError:
            pass
    # The two boundary values HeyReach's own advice brackets (1..30) must
    # NOT raise.
    for ok in (1, 7, 12, 30):
        seq = LinkedInSequence(note=CANONICAL_NOTE, request_delay_after_days=0,
                               messages=CANONICAL_MESSAGES, accept_wait_days=ok,
                               view_profile_on_no_accept=False)
        build_sequence_tree(seq)  # must not raise


def test_accept_wait_days_round_trip_preserves_both_delays():
    # accept_wait_days=10 (the root's own accept-check wait) and a
    # request_delay_after_days=2 (a DIFFERENT accept -> message-1 wait) at
    # once, plus the canonical [3, 7, 0] message delays — the round trip
    # must keep all of these distinct, never conflating the accept wait
    # with either the request delay or a message delay.
    seq = LinkedInSequence(note=CANONICAL_NOTE, request_delay_after_days=2,
                           messages=CANONICAL_MESSAGES, accept_wait_days=10,
                           view_profile_on_no_accept=False)
    tree = build_sequence_tree(seq)
    back = read_sequence_tree(tree)
    check("round trip recovers accept_wait_days=10 unchanged",
          back.accept_wait_days, 10)
    check("round trip recovers request_delay_after_days=2 unchanged, "
          "not conflated with accept_wait_days",
          back.request_delay_after_days, 2)
    check("round trip recovers the message delays [3, 7, 0] unchanged",
          [m.delay_after_days for m in back.messages], [3, 7, 0])
    check("read_sequence_tree(build_sequence_tree(seq)) == seq, in full",
          back, seq)


def test_accept_wait_days_read_off_the_real_wire_field():
    # Direct wire-level check, independent of build_sequence_tree: a
    # hand-built tree with a non-default root actionDelay must read back
    # as accept_wait_days, not as request_delay_after_days or a message
    # delay.
    tree = json.loads(json.dumps(fx("sequence_built_4step.json")))
    tree["actionDelay"] = 12
    seq = read_sequence_tree(tree)
    check("read_sequence_tree recovers a hand-set root actionDelay=12 as accept_wait_days",
          seq.accept_wait_days, 12)
    check("request_delay_after_days is untouched by that same edit",
          seq.request_delay_after_days, 0)
    check("message delays are untouched by that same edit",
          [m.delay_after_days for m in seq.messages], [3, 7, 0])


# ══════════════════════════════════════════════════════════════ step bridge

def test_step_bridge_round_trips_canonical_spec():
    seq = _canonical_sequence()
    steps = steps_from_sequence(seq)
    check("steps_from_sequence returns request + 3 messages", len(steps), 4)
    check("steps[0] is the connection request: note as variants[0].body",
          steps[0].variants[0].body, CANONICAL_NOTE)
    check("steps[0].delay_after_days is the request_delay_after_days",
          steps[0].delay_after_days, seq.request_delay_after_days)
    check("steps[1:] are the message steps, unchanged",
          steps[1:], tuple(CANONICAL_MESSAGES))

    back = sequence_from_steps(steps)
    check("sequence_from_steps(steps_from_sequence(seq)) == seq", back, seq)


def test_set_sequence_accepts_steps_or_sequence_identically():
    seq = _canonical_sequence()
    steps = steps_from_sequence(seq)

    # set_sequence writes then reads back via GetCampaignSequence to
    # verify — both routes are stubbed, the read side echoing the exact
    # golden tree for this canonical spec so the write verifies clean.
    router_a = _router({
        ("POST", "/campaign/UpdateSequence"): {"ok": True},
        ("GET", "/campaign/GetCampaignSequence"): "sequence_built_4step.json",
    })
    p_a = HeyReachProvider(api_key="test-key", dry_run=False)
    p_a._request = router_a
    p_a.set_sequence("502268", steps)

    router_b = _router({
        ("POST", "/campaign/UpdateSequence"): {"ok": True},
        ("GET", "/campaign/GetCampaignSequence"): "sequence_built_4step.json",
    })
    p_b = HeyReachProvider(api_key="test-key", dry_run=False)
    p_b._request = router_b
    p_b.set_sequence("502268", seq)

    # Each call is one POST (the write) plus one GET (the read-back verify).
    post_a = [c for c in router_a.calls if c[0] == "POST"]
    post_b = [c for c in router_b.calls if c[0] == "POST"]
    check("set_sequence(list[Step]) issues exactly one write call", len(post_a), 1)
    check("set_sequence(LinkedInSequence) issues exactly one write call", len(post_b), 1)
    check("both call shapes produce the IDENTICAL request body",
          post_a[0][2], post_b[0][2])


def test_flatten_for_compare_includes_request_delay_after_days():
    # Confirmed finding: `_flatten_for_compare` only looked at `seq.note`
    # and `seq.messages`, so two sequences differing ONLY in
    # `request_delay_after_days` used to flatten identically — the exact
    # gap this test pins shut. The tuple shape is now
    # `(note, accept_wait_days, request_delay_after_days, messages)` —
    # `request_delay_after_days` rides at index 2, `accept_wait_days` at
    # index 1, checked separately below.
    base = _canonical_sequence()
    changed = LinkedInSequence(note=base.note, messages=base.messages,
                               request_delay_after_days=5,
                               accept_wait_days=base.accept_wait_days,
                               view_profile_on_no_accept=base.view_profile_on_no_accept)
    check("request_delay_after_days=0 vs =5 (note and messages identical) "
          "flatten to DIFFERENT tuples",
          _flatten_for_compare(base) == _flatten_for_compare(changed), False)
    check("request_delay_after_days rides as its own element (index 2), not "
          "folded into the first message's tuple",
          _flatten_for_compare(changed)[2], 5)
    check("accept_wait_days is UNCHANGED between base and changed (only "
          "request_delay_after_days differs)",
          _flatten_for_compare(changed)[1], _flatten_for_compare(base)[1])


def test_flatten_for_compare_includes_accept_wait_days_separately():
    # The accept-check-delay counterpart of the test above: two sequences
    # differing ONLY in `accept_wait_days` must flatten to different
    # tuples, with the accept wait riding at its own index (1), never
    # folded into `request_delay_after_days` (index 2) or any message's
    # own delay (index 3).
    base = _canonical_sequence()
    changed = LinkedInSequence(note=base.note, messages=base.messages,
                               request_delay_after_days=base.request_delay_after_days,
                               accept_wait_days=10,
                               view_profile_on_no_accept=base.view_profile_on_no_accept)
    check("accept_wait_days=7 vs =10 (everything else identical) flatten "
          "to DIFFERENT tuples",
          _flatten_for_compare(base) == _flatten_for_compare(changed), False)
    check("accept_wait_days rides as its own element (index 1)",
          _flatten_for_compare(changed)[1], 10)
    check("request_delay_after_days (index 2) is UNCHANGED between base and changed",
          _flatten_for_compare(changed)[2], _flatten_for_compare(base)[2])
    check("message delays (index 3) are UNCHANGED between base and changed",
          _flatten_for_compare(changed)[3], _flatten_for_compare(base)[3])


def test_set_sequence_catches_a_heyreach_side_request_delay_normalisation():
    # The live-probe version of the finding above. `request_delay_after_days`
    # is written onto the WIRE tree's first MESSAGE node's own `actionDelay`
    # (build_sequence_tree's docstring: each MESSAGE's actionDelay is the
    # previous step's delay_after_days — for message 1, that "previous
    # step" is the connection request itself). Simulating HeyReach
    # normalising that one field away on read-back must still trip
    # `HeyReachSequenceMismatch`.
    seq = LinkedInSequence(note=CANONICAL_NOTE, request_delay_after_days=5,
                           messages=CANONICAL_MESSAGES, view_profile_on_no_accept=False)
    tree = build_sequence_tree(seq)
    mutated = json.loads(json.dumps(tree))
    first_message = mutated["conditionalNode"]
    check("sanity: request_delay_after_days lands on the first MESSAGE "
          "node's own actionDelay in the built tree",
          (first_message["nodeType"], first_message["actionDelay"]), ("MESSAGE", 5))
    first_message["actionDelay"] = 0  # HeyReach-side normalisation, simulated

    router = _router({
        ("POST", "/campaign/UpdateSequence"): {"ok": True},
        ("GET", "/campaign/GetCampaignSequence"): mutated,
    })
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = router
    try:
        p.set_sequence("502268", seq)
        FAILURES.append("set_sequence should raise HeyReachSequenceMismatch when "
                        "HeyReach normalises request_delay_after_days away")
    except HeyReachSequenceMismatch as e:
        # Tuple shape: (note, accept_wait_days, request_delay_after_days,
        # messages). Only request_delay_after_days (index 2) moved — the
        # root's own actionDelay (accept_wait_days, index 1) was never
        # touched by this mutation, and must not be reported as mismatched.
        check("the mismatch is on request_delay_after_days (index 2) only — "
              "note, accept_wait_days and messages all still match",
              (e.sent[0] == e.read_back[0], e.sent[1] == e.read_back[1],
               e.sent[2] == e.read_back[2], e.sent[3] == e.read_back[3]),
              (True, True, False, True))


def test_set_sequence_pins_shape_only_after_read_back_passes_and_falls_through_on_mismatch():
    # Confirmed finding: the OLD code committed `self._sequence_body_shape`
    # right after the POST didn't raise, BEFORE the read-back ran — so a
    # shape that 2xx'd as a no-op (ASP.NET model binding silently ignores
    # an unrecognised body property rather than 400ing) got PINNED FOREVER,
    # and the correct, untried shape was never reached again on ANY later
    # call in the same provider instance. Simulated here: shape "sequence"
    # 2xxs but the vendor silently ignores the unrecognised key and never
    # updates its stored tree (a stale tree comes back on read-back);
    # "campaignSequence" is the shape the vendor actually reads.
    seq = _canonical_sequence()
    real_tree = build_sequence_tree(seq)
    stale_tree = build_sequence_tree(LinkedInSequence(
        note="stale", request_delay_after_days=0,
        messages=(Step(delay_after_days=0, variants=(Variant(body="stale message"),)),),
        view_profile_on_no_accept=False,
    ))

    posts: list[str] = []
    gets = 0

    def _request(method, path, body=None, params=None):
        nonlocal gets
        if method == "POST" and path == "/campaign/UpdateSequence":
            if "campaignSequence" in body:
                posts.append("campaignSequence")
                return {"ok": True}
            if "sequence" in body and "rootNode" not in body["sequence"]:
                posts.append("sequence")
                return {"ok": True}  # 2xx, but the vendor silently no-ops this shape
            raise AssertionError(f"unexpected UpdateSequence body: {body!r}")
        if method == "GET" and path == "/campaign/GetCampaignSequence":
            gets += 1
            # The vendor only ever actually stores what came in under
            # "campaignSequence" — "sequence" writes never took.
            return real_tree if "campaignSequence" in posts else stale_tree
        raise AssertionError(f"unexpected call: {method} {path}")

    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = _request
    p.set_sequence("502268", seq)  # must not raise

    check("both shapes were tried, in ladder order, before one matched",
          posts, ["sequence", "campaignSequence"])
    check("a read-back ran after EACH shape that didn't raise (not just the winner)",
          gets, 2)
    check("only the shape whose read-back actually matched gets pinned",
          p._sequence_body_shape, "campaignSequence")

    # A LATER call on the SAME instance goes straight to the pinned shape —
    # the ladder is never re-tried once a real match has been found.
    posts.clear()
    p.set_sequence("502268", seq)
    check("a later call on the same instance uses only the pinned shape",
          posts, ["campaignSequence"])


# ══════════════════════════════════════════════════════════════════ leads

def test_lead_payload_keeps_profile_url_byte_for_byte():
    lead = {
        "first_name": "Jane", "last_name": "Doe", "company_name": "Acme PM",
        "linkedin": "https://www.linkedin.com/in/jane-doe/",
        "outreach_hook": "saw your post on Q3 vacancy numbers",
    }
    body = lead_payload(lead)
    check("profileUrl kept byte-for-byte (no lowercase, no www strip, no trailing-slash strip)",
          body["profileUrl"], "https://www.linkedin.com/in/jane-doe/")


def test_lead_payload_requires_a_profile_url():
    lead = {"first_name": "No", "last_name": "Profile", "company_name": "Acme PM"}
    try:
        lead_payload(lead)
        FAILURES.append("lead_payload should refuse a lead with no profile URL")
    except HeyReachError:
        pass


def test_custom_user_fields_ordering_and_dropped_empties():
    # customUserFields is built from lead["custom_variables"] (falling back
    # to lead["custom_fields"]), exactly like smartlead.lead_body's own
    # `custom = dict(lead.get("custom_variables") or lead.get("custom_fields") or {})`
    # convention — not from flat top-level lead keys.
    lead = {
        "linkedin": "https://www.linkedin.com/in/dana",
        "custom_variables": {
            "first_name": "Dana",
            "company_name": "Example PM",
            "outreach_hook": "the Q3 vacancy numbers",
            "sender_first_name": "Luka",
            "zzz_extra": "last alphabetically",
            "aaa_extra": "first alphabetically",
            "unit_count": 640,
            "middle_name": None,
            "nickname": "",
        },
    }
    body = lead_payload(lead)
    names = [f["name"] for f in body["customUserFields"]]
    check("customUserFields ordering: fixed four, then the rest alphabetically",
          names,
          ["first_name", "company_name", "outreach_hook", "sender_first_name",
           "aaa_extra", "unit_count", "zzz_extra"])
    check("a None value is dropped, never sent as a field",
          "middle_name" in names, False)
    check("an empty-string value is dropped, never sent as ''",
          "nickname" in names, False)


def test_add_leads_batches_100_and_round_robins_seats():
    # add_leads(cid, leads) resolves seats via `seat_ids(cid)`, cached on
    # `_seats_by_campaign` (the same cache `assign_accounts` populates
    # live) — there is no `seats` parameter on the real method, so the
    # campaign's two seats are seeded directly onto that cache here.
    # `_accounts_cache` is seeded too — no lead here carries a
    # sender_first_name of its own, so add_leads needs the seats' own
    # first names to fill it, which means an `accounts()` call; seeding
    # the cache directly is what keeps this a no-network test.
    cid = "502268"
    leads = [
        {"linkedin": f"https://www.linkedin.com/in/lead-{i}", "first_name": f"Lead{i}",
         "company_name": "Acme PM"}
        for i in range(250)
    ]

    calls: list[dict] = []

    def _request(method, path, body=None, params=None):
        assert method == "POST" and path.startswith("/campaign/AddLeadsToCampaignV2"), (method, path)
        calls.append(body)
        n = len(body["accountLeadPairs"])
        return {"addedLeadsCount": n, "updatedLeadsCount": 0, "failedLeadsCount": 0}

    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = _request
    p._seats_by_campaign[cid] = [210622, 210999]
    p._accounts_cache = {
        "luka@naironai.com": Account(email="luka@naironai.com", from_name="Luka",
                                     healthy=True, raw={"id": 210622, "firstName": "Luka"}),
        "mahan@naironai.com": Account(email="mahan@naironai.com", from_name="Mahan",
                                      healthy=True, raw={"id": 210999, "firstName": "Mahan"}),
    }
    result = p.add_leads(cid, leads)

    check("exactly 3 AddLeadsToCampaignV2 calls", len(calls), 3)
    check("batch sizes are 100/100/50",
          [len(c["accountLeadPairs"]) for c in calls], [100, 100, 50])

    all_pairs = [pair for c in calls for pair in c["accountLeadPairs"]]
    seat_ids_seen = {pair["linkedInAccountId"] for pair in all_pairs}
    check("every pair carries a linkedInAccountId drawn from the campaign's two seats",
          seat_ids_seen, {210622, 210999})
    check("round robin: seat ids alternate in order across the 250 leads",
          [pair["linkedInAccountId"] for pair in all_pairs[:4]],
          [210622, 210999, 210622, 210999])

    def sender_first_name(pair):
        fields = pair["lead"].get("customUserFields") or []
        return next((f["value"] for f in fields if f["name"] == "sender_first_name"), None)

    check("sender_first_name is filled from the PAIRED seat's own name, every pair",
          [sender_first_name(p) for p in all_pairs[:4]], ["Luka", "Mahan", "Luka", "Mahan"])

    check("summed result shape", result, {"added": 250, "updated": 0, "failed": 0, "batches": 3})


def test_add_leads_round_robin_persists_across_separate_add_lead_calls():
    # Confirmed finding: `add_leads` used to initialise a LOCAL `rr = 0` on
    # every call, so every call started back at seats[0]. `dispatch.py`
    # pushes one lead per call — `add_lead(cid, payload)` ->
    # `add_leads(cid, [payload])` — so real production traffic never took
    # the 250-in-one-call path the test above exercises; it called
    # `add_leads` with exactly ONE lead, four times in a row here, mirroring
    # the real call shape byte for byte.
    cid = "502268"
    calls: list[dict] = []

    def _request(method, path, body=None, params=None):
        calls.append(body)
        pair = body["accountLeadPairs"][0]
        return {"addedLeadsCount": 1, "updatedLeadsCount": 0, "failedLeadsCount": 0}

    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = _request
    p._seats_by_campaign[cid] = [210622, 210999]
    p._accounts_cache = {
        "luka@naironai.com": Account(email="luka@naironai.com", from_name="Luka",
                                     healthy=True, raw={"id": 210622, "firstName": "Luka"}),
        "mahan@naironai.com": Account(email="mahan@naironai.com", from_name="Mahan",
                                      healthy=True, raw={"id": 210999, "firstName": "Mahan"}),
    }
    for i in range(4):
        lead = {"linkedin": f"https://www.linkedin.com/in/lead-{i}", "first_name": f"Lead{i}",
               "company_name": "Acme PM"}
        assert p.add_lead(cid, lead) is True

    seats_seen = [c["accountLeadPairs"][0]["linkedInAccountId"] for c in calls]
    check("4 SEPARATE add_lead calls on the same campaign alternate seats, "
          "not pin to seats[0] every time",
          seats_seen, [210622, 210999, 210622, 210999])


def test_add_leads_request_body_matches_golden_fixture():
    # Two leads, each already carrying its own sender_id (so add_leads never
    # needs seat_ids/round-robin) -- matches add_leads_request_expected.json
    # exactly: profileUrl byte-for-byte (www. + trailing slash preserved on
    # lead 1), firstName/lastName/companyName/position, customUserFields in
    # the fixed-four-then-alphabetical order.
    lead1 = {
        "linkedin": "https://www.linkedin.com/in/jane-doe/",
        "first_name": "Jane", "last_name": "Doe",
        "company_name": "Acme Property Management", "title": "Leasing Manager",
        "sender_id": 210622,
        "custom_variables": {
            "first_name": "Jane", "company_name": "Acme Property Management",
            "outreach_hook": "saw your post on Q3 vacancy numbers",
            "sender_first_name": "Luka",
            "zzz_extra": "last alphabetically", "aaa_extra": "first alphabetically",
        },
    }
    lead2 = {
        "linkedin": "https://www.linkedin.com/in/john-smith",
        "first_name": "John", "last_name": "Smith",
        "company_name": "Beta Realty", "title": "Regional Manager",
        "sender_id": 210999,
        "custom_variables": {
            "first_name": "John", "company_name": "Beta Realty",
            "outreach_hook": "noticed your recent hire in ops",
            "sender_first_name": "Mahan",
        },
    }
    calls: list[dict] = []

    def _request(method, path, body=None, params=None):
        assert method == "POST" and path.startswith("/campaign/AddLeadsToCampaignV2"), (method, path)
        calls.append(body)
        return fx("add_leads_response.json")

    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = _request
    p.add_leads("502268", [lead1, lead2])

    check("exactly one AddLeadsToCampaignV2 call for a 2-lead push", len(calls), 1)
    want = fx("add_leads_request_expected.json")
    want = {k: v for k, v in want.items() if k != "_note"}
    check("add_leads' request body matches the golden fixture byte-for-byte", calls[0], want)


def test_add_leads_summarizes_the_documented_response_shape():
    lead = {"linkedin": "https://www.linkedin.com/in/single-lead", "first_name": "Sam",
           "company_name": "Acme PM"}

    def _request(method, path, body=None, params=None):
        assert method == "POST" and path.startswith("/campaign/AddLeadsToCampaignV2"), (method, path)
        return fx("add_leads_response.json")

    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = _request
    p._seats_by_campaign["502268"] = [210622]
    # Empty, not unset: proves add_leads never makes a network call to
    # resolve a name it can't find, the same honest "seat not resolvable"
    # posture `accounts()` itself documents for the 0-seats gap.
    p._accounts_cache = {}
    result = p.add_leads("502268", [lead])

    fixture = fx("add_leads_response.json")
    check("add_leads' summary reflects the documented addedLeadsCount",
          result["added"], fixture["addedLeadsCount"])
    check("add_leads' summary reflects the documented updatedLeadsCount",
          result["updated"], fixture["updatedLeadsCount"])
    check("add_leads' summary reflects the documented failedLeadsCount",
          result["failed"], fixture["failedLeadsCount"])
    check("one batch for a single lead", result["batches"], 1)


def test_add_leads_sender_first_name_without_sender_id_is_refused():
    # add_leads' guard reads sender_first_name out of the SAME nested
    # custom_variables (or custom_fields) dict lead_payload does, not a
    # flat top-level key — `sender_id` itself is the one field that does
    # live top-level (it is never a template variable).
    cid = "502268"
    bad_lead = {"linkedin": "https://www.linkedin.com/in/x",
               "custom_variables": {"first_name": "X", "company_name": "Acme",
                                     "sender_first_name": "Luka"}}
    try:
        HeyReachProvider(api_key="test-key", dry_run=False).add_leads(cid, [bad_lead])
        FAILURES.append("add_leads should refuse a lead with sender_first_name but no sender_id")
    except HeyReachError:
        pass

    good_lead = {"linkedin": "https://www.linkedin.com/in/y",
                "custom_variables": {"first_name": "Y", "company_name": "Acme",
                                     "sender_first_name": "Mahan"},
                "sender_id": 999999}
    seen = {}

    def _request(method, path, body=None, params=None):
        seen["pair"] = body["accountLeadPairs"][0]
        return {"addedLeadsCount": 1, "updatedLeadsCount": 0, "failedLeadsCount": 0}

    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = _request
    p.add_leads(cid, [good_lead])
    check("an explicit sender_id is used verbatim, not the round-robin seat",
          seen["pair"]["linkedInAccountId"], 999999)


def test_add_lead_raises_on_a_reported_failure_instead_of_returning_false():
    # Confirmed finding: `AddLeadsToCampaignV2` reports outcomes in a 200
    # body, never an HTTP error — `dispatch.py`'s rollback (`PushFailed`)
    # triggers ONLY on an exception, so `add_lead` returning `False` on a
    # reported failure would leave the enrollment row dispatch already
    # wrote lying `outcome: Active` for a lead never actually pushed.
    lead = {"linkedin": "https://www.linkedin.com/in/failed-lead",
           "first_name": "Sam", "company_name": "Acme PM"}
    cid = "502268"

    def _failed(method, path, body=None, params=None):
        return {"addedLeadsCount": 0, "updatedLeadsCount": 0, "failedLeadsCount": 1}

    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = _failed
    p._seats_by_campaign[cid] = [210622]
    p._accounts_cache = {}
    try:
        p.add_lead(cid, lead)
        FAILURES.append("add_lead should raise when HeyReach reports failedLeadsCount > 0")
    except HeyReachError:
        pass

    def _silently_dropped(method, path, body=None, params=None):
        # No failure reported either — e.g. a campaign exclusion flag
        # silently skipped the lead. All counts read 0.
        return {"addedLeadsCount": 0, "updatedLeadsCount": 0, "failedLeadsCount": 0}

    p2 = HeyReachProvider(api_key="test-key", dry_run=False)
    p2._request = _silently_dropped
    p2._seats_by_campaign[cid] = [210622]
    p2._accounts_cache = {}
    try:
        p2.add_lead(cid, lead)
        FAILURES.append("add_lead should raise when a batch reports zero adds AND "
                        "zero failures for a single lead")
    except HeyReachError:
        pass

    def _succeeded(method, path, body=None, params=None):
        return {"addedLeadsCount": 1, "updatedLeadsCount": 0, "failedLeadsCount": 0}

    p3 = HeyReachProvider(api_key="test-key", dry_run=False)
    p3._request = _succeeded
    p3._seats_by_campaign[cid] = [210622]
    p3._accounts_cache = {}
    check("add_lead still returns True on a genuine success",
          p3.add_lead(cid, lead), True)

    p4 = HeyReachProvider(api_key="", dry_run=True)
    p4._request = _no_call
    check("add_lead still returns True in dry run, with no request made",
          p4.add_lead(cid, lead), True)


def test_pause_lead_resolves_profile_url_via_campaign_leads():
    cid = "502268"
    calls: list[tuple[str, str, dict]] = []

    def _request(method, path, body=None, params=None):
        calls.append((method, path, body))
        if method == "POST" and path.startswith("/campaign/GetLeadsFromCampaign"):
            return fx("campaign_leads_502268.json")
        assert method == "POST" and path.startswith("/campaign/StopLeadInCampaign"), (method, path)
        return {}

    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = _request
    ok = p.pause_lead(cid, "https://www.linkedin.com/in/healthy-lead")
    check("pause_lead resolves the healthy lead's profile URL and returns True", ok, True)
    stop_calls = [c for c in calls if c[1].startswith("/campaign/StopLeadInCampaign")]
    check("exactly one StopLeadInCampaign call", len(stop_calls), 1)
    check("StopLeadInCampaign carries the resolved leadMemberId (88002), not the profile URL",
          stop_calls[0][2]["leadMemberId"], 88002)

    calls.clear()
    missing = p.pause_lead(cid, "https://www.linkedin.com/in/nobody-here")
    check("an unresolvable profile URL returns False", missing, False)
    check("no StopLeadInCampaign call for an unresolved lead",
          any(c[1].startswith("/campaign/StopLeadInCampaign") for c in calls), False)

    calls.clear()
    digit_ok = p.pause_lead(cid, "88001")
    check("an all-digit ident is used verbatim as the leadMemberId (returns True)", digit_ok, True)
    check("no GetLeadsFromCampaign call for a digit ident (no resolution needed)",
          any(c[1].startswith("/campaign/GetLeadsFromCampaign") for c in calls), False)


# ══════════════════════════════════════════════════════════════ dry run / no writes

WRITE_METHODS_AND_ARGS = {
    "activate": ("502268",),
    "set_sequence": ("502268", _canonical_sequence()),
    "assign_accounts": ("502268", [210622]),
    "rename_campaign": ("502268", "new name"),
    "update_campaign": ("502268", {"name": "x"}),
    "create_campaign": ("zz-dry-run-test", {}),
}


def test_add_leads_dry_run_makes_zero_requests_and_counts_skipped():
    p = HeyReachProvider(api_key="FAKE-KEY-LOOKS-REAL", dry_run=True)
    p._request = _no_call
    leads = [{"linkedin": f"https://www.linkedin.com/in/dry-{i}", "first_name": "X",
             "company_name": "Acme"} for i in range(7)]
    result = p.add_leads("502268", leads)
    check("dry_run add_leads makes zero requests (the _no_call stub never raised)", True, True)
    check("pushes_skipped incremented by the lead count", p.pushes_skipped, 7)
    check("dry_run add_leads reports dry_run: True", result.get("dry_run"), True)


def test_write_methods_make_zero_requests_in_dry_run():
    # `_no_call` raises AssertionError the instant `_request` is reached —
    # caught and recorded per-method (rather than left to crash the whole
    # run) so one method's real violation doesn't hide every other
    # method's result.
    for name, args in WRITE_METHODS_AND_ARGS.items():
        p = HeyReachProvider(api_key="FAKE-KEY-LOOKS-REAL", dry_run=True)
        p._request = _no_call
        try:
            getattr(p, name)(*args)
        except AssertionError as e:
            FAILURES.append(f"{name}(*{args!r}) with dry_run=True must make zero requests: {e}")


def test_write_methods_make_zero_requests_with_no_key_even_when_not_dry_run():
    for name, args in WRITE_METHODS_AND_ARGS.items():
        p = HeyReachProvider(api_key="", dry_run=False)
        p._request = _no_call
        try:
            getattr(p, name)(*args)
        except AssertionError as e:
            FAILURES.append(f"{name}(*{args!r}) with api_key='' must make zero requests: {e}")


def test_unsubscribe_lead_never_writes_in_any_combination():
    check("HEYREACH_UNSUBSCRIBE_SUPPORTED is False", HEYREACH_UNSUBSCRIBE_SUPPORTED, False)
    for dry_run in (True, False):
        for api_key in ("", "test-key"):
            p = HeyReachProvider(api_key=api_key, dry_run=dry_run)
            p._request = _no_call
            check(f"unsubscribe_lead(dry_run={dry_run}, keyed={bool(api_key)}) returns False",
                  p.unsubscribe_lead("a@x.com"), False)


# ══════════════════════════════════════════════════════════════ campaigns

def test_assemble_campaign_status_and_senders():
    camp = fx("campaign_get_by_id_502268.json")
    seq_tree = fx("campaign_sequence_502268.json")

    c_empty = assemble_campaign(camp, seq_tree, {})
    check("status FAILED -> unhealthy", c_empty.status, "unhealthy")
    check("status is a valid normalised word", c_empty.status in provider.STATUSES, True)
    check("senders falls back to heyreach:<id> when accounts() is empty",
          c_empty.senders, ("heyreach:210622",))

    seats = fx("li_account_get_all_two_seats.json")
    # assemble_campaign's own senders lookup ignores the dict KEY entirely —
    # it rebuilds its id index from each Account's `.raw["id"]` (matching
    # how `HeyReachProvider.accounts()` itself keys by email/profile, not
    # id) — so `.raw` must carry the real seat row for the id to resolve.
    accounts = {
        str(item["id"]): Account(email=item["emailAddress"].lower(),
                                 from_name=item["firstName"], healthy=item["authIsValid"],
                                 raw=item)
        for item in seats["items"]
    }
    c_with_accounts = assemble_campaign(camp, seq_tree, accounts)
    check("senders uses the lowercased email when accounts() has the seat",
          c_with_accounts.senders, ("lukaericba@gmail.com",))


def test_status_word_all_eight_and_unknown():
    documented = {
        "DRAFT": "draft", "IN_PROGRESS": "active", "PAUSED": "paused",
        "FINISHED": "completed", "CANCELED": "stopped", "FAILED": "unhealthy",
        "STARTING": "active", "SCHEDULED": "draft",
    }
    check("exactly the 8 documented HeyReach statuses are covered", len(documented), 8)
    for raw, want in documented.items():
        got = status_word(raw)
        check(f"status_word({raw!r}) is a valid provider.STATUSES word", got in provider.STATUSES, True)
        check(f"status_word({raw!r})", got, want)

    for guess in (None, "", "WAT", 123):
        check(f"status_word({guess!r}) never guesses -> 'unknown'", status_word(guess), "unknown")


def test_create_campaign_refuses_a_51_char_name():
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = _no_call
    name = "x" * 51
    try:
        p.create_campaign(name, {})
        FAILURES.append("create_campaign should refuse a 51-char name before any request")
    except HeyReachError:
        pass
    # 50 exactly must be accepted at the length gate (a real request would
    # follow; the fixture-backed request stub here just proves it wasn't
    # the length check that raised). create_campaign both creates AND
    # reads the campaign back to verify the name landed, so GetById is
    # stubbed too.
    created_row = {"id": 999, "name": "x" * 50, "status": "DRAFT", "campaignAccountIds": []}
    ok_router = _router({
        ("POST", "/campaign/Create"): created_row,
        ("GET", "/campaign/GetById"): created_row,
        ("GET", "/campaign/GetCampaignSequence"): None,
        ("POST", "/li_account/GetAll"): {"totalCount": 0, "items": []},
    })
    p2 = HeyReachProvider(api_key="test-key", dry_run=False)
    p2._request = ok_router
    p2.create_campaign("x" * 50, {})
    create_calls = [c for c in ok_router.calls if c[1] == "/campaign/Create"]
    check("a 50-char name reaches _request", len(create_calls), 1)


def test_create_campaign_sends_linkedin_account_ids_under_the_apis_own_spelling():
    # Live-confirmed 2026-09-17 (tools/ingest/runs/2026-09-17-wpl1-smoke-write.json):
    # POST /campaign/Create 400s "The LinkedInAccountIds field is
    # required." — the API's own field is `LinkedInAccountIds`, never the
    # `accountIds` this method used to send. When `config["account_ids"]`
    # IS supplied, the body must carry the API's real spelling.
    created_row = {"id": 999, "name": "with-seats", "status": "DRAFT",
                   "campaignAccountIds": [210622, 210999]}
    router = _router({
        ("POST", "/campaign/Create"): created_row,
        ("GET", "/campaign/GetById"): created_row,
        ("GET", "/campaign/GetCampaignSequence"): None,
        ("POST", "/li_account/GetAll"): {"totalCount": 0, "items": []},
    })
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = router
    p.create_campaign("with-seats", {"account_ids": [210622, 210999]})

    create_calls = [c for c in router.calls if c[1] == "/campaign/Create"]
    check("exactly one Create call", len(create_calls), 1)
    body = create_calls[0][2]
    check("the create body carries LinkedInAccountIds, the API's own spelling",
          body.get("LinkedInAccountIds"), [210622, 210999])
    check("the create body never carries the old, wrong 'accountIds' key",
          "accountIds" in body, False)


def test_update_campaign_refuses_status_and_route_patch_splits():
    p = HeyReachProvider(api_key="", dry_run=True)
    p._request = _no_call
    try:
        p.update_campaign("cmp-1", {"status": "IN_PROGRESS"})
        FAILURES.append("update_campaign should refuse a 'status' key with ValueError")
    except ValueError:
        pass

    routed = route_patch({
        "name": "new name",
        "excludeContactedFromOtherCampaigns": True,
        "timezone": "America/Detroit",
        "start": "09:00",
    })
    check("route_patch splits into settings/schedule only", set(routed.keys()) <= {"settings", "schedule"}, True)
    check("name routes to settings", "name" in routed.get("settings", {}), True)
    check("excludeContactedFromOtherCampaigns routes to settings",
          "excludeContactedFromOtherCampaigns" in routed.get("settings", {}), True)
    check("timezone routes to schedule", "timezone" in routed.get("schedule", {}), True)
    check("start routes to schedule", "start" in routed.get("schedule", {}), True)

    try:
        route_patch({"totally_unrouteable_field": 1})
        FAILURES.append("route_patch should raise ValueError on an unrouteable key")
    except ValueError as e:
        check("route_patch's ValueError names the bad key", "totally_unrouteable_field" in str(e), True)


def test_read_back_value_translates_the_nested_raw_shape():
    # PURE unit test of the translator itself: a real GetById body never
    # carries `listId` (it's `linkedInUserListId`) or a flat
    # timezone/days/start/end (they're nested under `campaignSchedule`,
    # with HeyReach's own alternate spellings on top).
    raw = {
        "id": 777, "name": "cmp-777",
        "linkedInUserListId": 900,
        "campaignSchedule": {"timezone": "America/Detroit", "days": [1, 2, 3, 4, 5],
                             "start": "09:00", "end": "18:00"},
    }
    check("listId reads back via linkedInUserListId",
          heyreach._read_back_value(raw, "listId"), 900)
    check("timezone reads back via the nested campaignSchedule",
          heyreach._read_back_value(raw, "timezone"), "America/Detroit")
    check("days reads back via the nested campaignSchedule",
          heyreach._read_back_value(raw, "days"), [1, 2, 3, 4, 5])
    check("start reads back via the nested campaignSchedule",
          heyreach._read_back_value(raw, "start"), "09:00")
    check("end reads back via the nested campaignSchedule",
          heyreach._read_back_value(raw, "end"), "18:00")
    check("name reads back at the top level, unchanged",
          heyreach._read_back_value(raw, "name"), "cmp-777")

    # Alternate live spellings (assemble_campaign's own fallbacks) resolve
    # identically.
    raw_alt = {"campaignSchedule": {"tz": "America/Chicago", "days_of_the_week": [0],
                                    "startHour": "08:00", "endHour": "17:00"}}
    check("timezone falls back to tz", heyreach._read_back_value(raw_alt, "timezone"), "America/Chicago")
    check("days falls back to days_of_the_week", heyreach._read_back_value(raw_alt, "days"), [0])
    check("start falls back to startHour", heyreach._read_back_value(raw_alt, "start"), "08:00")
    check("end falls back to endHour", heyreach._read_back_value(raw_alt, "end"), "17:00")

    # No schedule at all on the raw body: every schedule field reads None,
    # never a crash.
    check("a missing campaignSchedule reads None, not a KeyError",
          heyreach._read_back_value({}, "timezone"), None)


def test_update_campaign_verifies_against_the_nested_raw_read_shape():
    # Before this fix, update_campaign compared route_patch's WRITE-side
    # field spellings against the raw GetById body untranslated — a body
    # that never carries `listId` (only `linkedInUserListId`) or a flat
    # timezone/days/start/end (only nested under `campaignSchedule`) — so
    # a write that landed exactly as sent still raised
    # "field(s) did not verify on read-back", unconditionally, for every
    # routable field. Status DRAFT throughout (never active, never
    # SCHEDULED) keeps this test isolated to the read-back translation
    # alone, not `_edit_and_recover`'s pause/resume/start behaviour.
    raw = {
        "id": 777, "name": "cmp-777", "status": "DRAFT",
        "campaignAccountIds": [],
        "linkedInUserListId": 900,
        "campaignSchedule": {"timezone": "America/Detroit", "days": [1, 2, 3, 4, 5],
                             "start": "09:00", "end": "18:00"},
    }
    router = _router({
        ("GET", "/campaign/GetById"): raw,
        ("GET", "/campaign/GetCampaignSequence"): None,
        ("POST", "/li_account/GetAll"): {"totalCount": 0, "items": []},
        ("POST", "/campaign/UpdateSettings"): {},
        ("POST", "/campaign/UpdateSchedule"): {},
    })
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = router

    result = p.update_campaign("777", {
        "listId": 900, "timezone": "America/Detroit", "days": [1, 2, 3, 4, 5],
        "start": "09:00", "end": "18:00",
    })
    check("update_campaign reports no unverified fields when the write actually landed",
          result["unverified"], [])
    check("PauseCampaign/ResumeCampaign/StartCampaign never called for a DRAFT campaign",
          any(c[1] in ("/campaign/PauseCampaign", "/campaign/ResumeCampaign",
                      "/campaign/StartCampaign") for c in router.calls),
          False)


def test_edit_and_recover_active_pauses_and_resumes():
    # GetById returns the POST-edit name throughout (this stub never
    # actually mutates state) — this test is about pause/resume plumbing,
    # not the separate name-verification path `rename_campaign`/
    # `test_create_campaign_refuses_a_51_char_name` already cover.
    raw = {"id": 555, "name": "cmp-555b", "status": "IN_PROGRESS", "campaignAccountIds": []}
    router = _router({
        ("GET", "/campaign/GetById"): raw,
        ("GET", "/campaign/GetCampaignSequence"): None,
        ("POST", "/li_account/GetAll"): {"totalCount": 0, "items": []},
        ("POST", "/campaign/PauseCampaign"): {},
        ("POST", "/campaign/ResumeCampaign"): {},
        ("POST", "/campaign/UpdateSettings"): {},
    })
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = router
    before_reactivations = p.reactivations

    p.update_campaign("555", {"name": "cmp-555b"})

    paths = [c[1] for c in router.calls]
    check("an active (IN_PROGRESS) campaign is paused before the edit",
          "/campaign/PauseCampaign" in paths, True)
    check("an active campaign is resumed after the edit",
          "/campaign/ResumeCampaign" in paths, True)
    check("StartCampaign is never called for the active-campaign recovery",
          "/campaign/StartCampaign" in paths, False)
    check("reactivations counted exactly once", p.reactivations, before_reactivations + 1)


def test_edit_and_recover_scheduled_restarts_instead_of_pausing():
    # Confirmed finding: `_edit_and_recover` used to check ONLY the
    # NORMALISED status against "active" — but a SCHEDULED campaign
    # normalises to our own "draft" word (HEYREACH_STATUS), so this branch
    # never fired for it at all, even though the method's own docstring
    # already documented that "an edit on a SCHEDULED campaign reverts it
    # to DRAFT" as a side effect. A settings/schedule edit on a SCHEDULED
    # campaign must recover by re-issuing StartCampaign afterward — never
    # Pause (SCHEDULED already accepts the edit directly) and never
    # silently left un-scheduled.
    raw = {"id": 666, "name": "cmp-666b", "status": "SCHEDULED", "campaignAccountIds": []}
    router = _router({
        ("GET", "/campaign/GetById"): raw,
        ("GET", "/campaign/GetCampaignSequence"): None,
        ("POST", "/li_account/GetAll"): {"totalCount": 0, "items": []},
        ("POST", "/campaign/StartCampaign"): {},
        ("POST", "/campaign/UpdateSettings"): {},
    })
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = router
    before_reactivations = p.reactivations

    p.update_campaign("666", {"name": "cmp-666b"})

    paths = [c[1] for c in router.calls]
    check("a SCHEDULED campaign is never paused (it already accepts the edit directly)",
          "/campaign/PauseCampaign" in paths, False)
    check("a SCHEDULED campaign's edit is recovered with StartCampaign, not ResumeCampaign",
          "/campaign/StartCampaign" in paths, True)
    check("ResumeCampaign is never called for the scheduled-campaign recovery",
          "/campaign/ResumeCampaign" in paths, False)
    check("reactivations counted exactly once for the scheduled recovery too",
          p.reactivations, before_reactivations + 1)

    # StartCampaign runs even when the edit itself raises — the campaign
    # this method's own edit un-scheduled must never be left un-scheduled
    # just because the edit failed, mirroring the active-campaign branch's
    # own "always recover in finally" guarantee.
    def _failing_edit():
        raise HeyReachError("boom")

    router2 = _router({
        ("GET", "/campaign/GetById"): raw,
        ("GET", "/campaign/GetCampaignSequence"): None,
        ("POST", "/li_account/GetAll"): {"totalCount": 0, "items": []},
        ("POST", "/campaign/StartCampaign"): {},
    })
    p2 = HeyReachProvider(api_key="test-key", dry_run=False)
    p2._request = router2
    try:
        p2._edit_and_recover("666", _failing_edit)
        FAILURES.append("_edit_and_recover should re-raise the edit's own exception")
    except HeyReachError as e:
        check("the edit's own exception is re-raised, not swallowed", str(e), "boom")
    check("StartCampaign still ran even though the edit raised",
          "/campaign/StartCampaign" in [c[1] for c in router2.calls], True)


def test_rename_campaign_pauses_and_resumes_an_active_campaign():
    # rename_campaign used to POST /campaign/UpdateSettings directly,
    # bypassing _edit_and_recover entirely, so this pause/resume plumbing
    # never ran for a rename at all.
    raw = {"id": 555, "name": "cmp-555-new", "status": "IN_PROGRESS", "campaignAccountIds": []}
    router = _router({
        ("GET", "/campaign/GetById"): raw,
        ("GET", "/campaign/GetCampaignSequence"): None,
        ("POST", "/li_account/GetAll"): {"totalCount": 0, "items": []},
        ("POST", "/campaign/PauseCampaign"): {},
        ("POST", "/campaign/ResumeCampaign"): {},
        ("POST", "/campaign/UpdateSettings"): {},
    })
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = router
    before_reactivations = p.reactivations

    result = p.rename_campaign("555", "cmp-555-new")

    paths = [c[1] for c in router.calls]
    check("rename_campaign pauses an active campaign before the edit",
          "/campaign/PauseCampaign" in paths, True)
    check("rename_campaign resumes an active campaign after the edit",
          "/campaign/ResumeCampaign" in paths, True)
    check("StartCampaign is never called for the active-campaign rename recovery",
          "/campaign/StartCampaign" in paths, False)
    check("reactivations counted for the active-campaign rename recovery",
          p.reactivations, before_reactivations + 1)
    check("rename_campaign still returns the verified name", result["name"], "cmp-555-new")


def test_rename_campaign_scheduled_restarts_instead_of_pausing():
    # Confirmed finding: `rename_campaign` called `POST
    # /campaign/UpdateSettings` directly instead of routing through
    # `_edit_and_recover` — so a SCHEDULED campaign (a legitimate
    # `activate()` outcome outside the sending window, per that method's
    # own docstring) renamed by `campaign_reconcile --provider heyreach`
    # would be silently reverted to DRAFT by HeyReach's own edit side
    # effect and never re-`StartCampaign`ed, with the rename's own
    # name-only read-back reporting success regardless. This is that exact
    # scenario, run against the real `rename_campaign` entry point rather
    # than `_edit_and_recover` directly.
    raw = {"id": 666, "name": "cmp-666-new", "status": "SCHEDULED", "campaignAccountIds": []}
    router = _router({
        ("GET", "/campaign/GetById"): raw,
        ("GET", "/campaign/GetCampaignSequence"): None,
        ("POST", "/li_account/GetAll"): {"totalCount": 0, "items": []},
        ("POST", "/campaign/StartCampaign"): {},
        ("POST", "/campaign/UpdateSettings"): {},
    })
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = router
    before_reactivations = p.reactivations

    result = p.rename_campaign("666", "cmp-666-new")

    paths = [c[1] for c in router.calls]
    check("rename_campaign issues the UpdateSettings write",
          "/campaign/UpdateSettings" in paths, True)
    check("a SCHEDULED campaign's rename is recovered with StartCampaign, "
          "not left un-scheduled", "/campaign/StartCampaign" in paths, True)
    check("a SCHEDULED campaign is never paused for a rename either",
          "/campaign/PauseCampaign" in paths, False)
    check("ResumeCampaign is never called for the scheduled-rename recovery",
          "/campaign/ResumeCampaign" in paths, False)
    check("reactivations counted for the scheduled-rename recovery",
          p.reactivations, before_reactivations + 1)
    check("rename_campaign still returns the verified name", result["name"], "cmp-666-new")


def test_campaigns_pages_and_stops_on_short_page():
    calls = []

    def _request(method, path, body=None, params=None):
        calls.append((method, path, body))
        if method == "POST" and path.startswith("/li_account/GetAll"):
            return {"totalCount": 0, "items": []}
        assert method == "POST" and path.startswith("/campaign/GetAll")
        check("every GetAll call asks for limit: 100", body.get("limit"), 100)
        if body.get("offset", 0) == 0:
            return fx("campaign_get_all_page1.json")
        return fx("campaign_get_all_page2.json")

    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = _request
    campaigns = p.campaigns()

    get_all_calls = [c for c in calls if c[1].startswith("/campaign/GetAll")]
    check("exactly two GetAll calls (100-row page then a short page)", len(get_all_calls), 2)
    check("all 102 campaigns collected", len(campaigns), 102)
    check("every row has empty steps (GetAll carries no sequence detail)",
          all(c.steps == () for c in campaigns), True)


def test_campaigns_parses_the_real_two_campaign_body():
    router = _router({
        ("POST", "/campaign/GetAll"): "campaign_get_all.json",
        ("POST", "/li_account/GetAll"): {"totalCount": 0, "items": []},
    })
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = router
    campaigns = p.campaigns()
    check("campaigns() returns exactly the 2 real campaigns", len(campaigns), 2)
    by_id = {c.id: c for c in campaigns}
    check("502268 status FAILED -> unhealthy", by_id["502268"].status, "unhealthy")
    check("502268 senders fall back to heyreach:<id> (no seats resolved)",
          by_id["502268"].senders, ("heyreach:210622",))
    check("476623 status DRAFT -> draft", by_id["476623"].status, "draft")
    check("476623 has no assigned senders (empty campaignAccountIds)", by_id["476623"].senders, ())
    check("GetAll rows carry no sequence detail: steps empty on both",
          all(c.steps == () for c in campaigns), True)


def test_accounts_returns_empty_dict_honestly_on_live_zero_seats():
    # `li_account_get_all_empty.json` is today's live truth (research §3,
    # reproduced four times): `POST /li_account/GetAll` returns 0 items even
    # though campaign 502268 still names `campaignAccountIds=[210622]`. This
    # is the exact q2 "unresolved" contradiction the smoke report records —
    # `accounts()` must return `{}` here, never fabricate a seat 210622 from
    # the campaign object just because it's known to exist elsewhere.
    router = _router({("POST", "/li_account/GetAll"): "li_account_get_all_empty.json"})
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = router
    got = p.accounts()
    check("accounts() == {} against the live-empty fixture, keyed and non-dry-run", got, {})
    calls = [c for c in router.calls if c[1].startswith("/li_account/GetAll")]
    check("exactly one GetAll call for a single short (0-item) page", len(calls), 1)

    # And the mismatch this proves: assemble_campaign against the SAME
    # empty accounts() result still falls back to `heyreach:210622` for
    # 502268's senders rather than resolving a real seat — the two facts
    # (0 live seats, a campaign naming seat 210622) coexist honestly.
    camp = fx("campaign_get_by_id_502268.json")
    seq_tree = fx("campaign_sequence_502268.json")
    c = assemble_campaign(camp, seq_tree, got)
    check("assemble_campaign senders fall back to heyreach:<id> when accounts() is {}",
          c.senders, ("heyreach:210622",))


# ══════════════════════════════════════════════════════════════ transport / limits

class _FakeHTTPResponse:
    def __init__(self, body: bytes, headers=None):
        self._body = body
        self.headers = headers or {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_request_sends_key_as_header_never_in_url():
    seen_requests = []
    real_urlopen = urllib.request.urlopen

    def fake_urlopen(req, timeout=None):
        seen_requests.append(req)
        raise urllib.error.HTTPError(req.full_url, 500, "Internal Server Error", {}, None)

    p = HeyReachProvider(api_key="super-secret-key-value", dry_run=False, max_retries=0)
    urllib.request.urlopen = fake_urlopen
    try:
        try:
            p._request("GET", "/campaign/GetById", params={"campaignId": 1})
            FAILURES.append("a 500 must raise HeyReachError")
        except HeyReachError as e:
            message = str(e)
            check("HeyReachError message does not contain the api key",
                  "super-secret-key-value" in message, False)
            check("HeyReachError message does not name the header",
                  "X-API-KEY" in message.upper(), False)
    finally:
        urllib.request.urlopen = real_urlopen

    check("at least one request was attempted", len(seen_requests) >= 1, True)
    req = seen_requests[0]
    check("no key anywhere in the built URL", "super-secret-key-value" in req.full_url, False)
    header_value = req.get_header("X-api-key") or req.get_header("X-Api-Key")
    check("X-API-KEY rides as a header, not the URL", header_value, "super-secret-key-value")


def test_backoff_on_429_then_gives_up():
    sleeps: list[float] = []
    attempts = {"n": 0}
    real_urlopen = urllib.request.urlopen

    def fake_urlopen(req, timeout=None):
        attempts["n"] += 1
        if attempts["n"] <= 2:
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests",
                                         {"Retry-After": "2"}, None)
        return _FakeHTTPResponse(b'{"ok": true}')

    p = HeyReachProvider(api_key="test-key", dry_run=False, max_retries=6,
                         sleep=lambda s: sleeps.append(s))
    urllib.request.urlopen = fake_urlopen
    try:
        result = p._request("GET", "/campaign/GetById", params={"campaignId": 1})
    finally:
        urllib.request.urlopen = real_urlopen

    check("the call eventually succeeded", result, {"ok": True})
    check("sleep called twice (two 429s before success)", len(sleeps), 2)
    check("Retry-After: 2 was honoured on the first sleep", sleeps[0], 2)

    # Now: gives up after max_retries.
    attempts2 = {"n": 0}
    sleeps2: list[float] = []

    def always_429(req, timeout=None):
        attempts2["n"] += 1
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests",
                                     {"Retry-After": "1"}, None)

    p2 = HeyReachProvider(api_key="test-key", dry_run=False, max_retries=2,
                          sleep=lambda s: sleeps2.append(s))
    urllib.request.urlopen = always_429
    try:
        try:
            p2._request("GET", "/campaign/GetById", params={"campaignId": 1})
            FAILURES.append("a 429 past max_retries must raise HeyReachError")
        except HeyReachError:
            pass
    finally:
        urllib.request.urlopen = real_urlopen
    check("gave up after max_retries (2) attempts of sleeping",
          len(sleeps2), 2)


def test_throttle_spaces_calls_and_honours_env_override():
    clock = {"t": 0.0}
    sleeps: list[float] = []
    p = HeyReachProvider(api_key="test-key", dry_run=False,
                         sleep=lambda s: (sleeps.append(s), clock.__setitem__("t", clock["t"] + s)),
                         clock=lambda: clock["t"])

    with _clean_heyreach_env():
        p._throttle()
        check("first _throttle() call never sleeps (nothing came before it)", sleeps, [])
        p._throttle()
        want_gap = 60.0 / HEYREACH_RATE_LIMIT_PER_MIN
        check("second call sleeps the default per-call gap", sleeps, [want_gap])

        os.environ["HEYREACH_RATE_LIMIT_PER_MIN"] = "120"
        sleeps.clear()
        clock["t"] = 0.0
        p2 = HeyReachProvider(api_key="test-key", dry_run=False,
                              sleep=lambda s: (sleeps.append(s), clock.__setitem__("t", clock["t"] + s)),
                              clock=lambda: clock["t"])
        p2._throttle()
        p2._throttle()
        check("HEYREACH_RATE_LIMIT_PER_MIN=120 halves the gap to 0.5s", sleeps, [0.5])


# ══════════════════════════════════════════════════════════════ events / webhooks

def test_to_event_ignored_and_no_send_events_equivalent():
    check("message_reply_received (HEYREACH_IGNORED) -> None",
          to_event(fx("webhook_payload_message_reply_received.json")), None)
    check("message_sent (no SEND_EVENTS equivalent) -> None",
          to_event(fx("webhook_payload_message_sent.json")), None)


def test_to_event_campaign_completed_and_auto_tags():
    completed_payload = fx("webhook_payload_campaign_completed.json")
    ev = to_event(completed_payload)
    check("campaign_completed -> Event.name campaign_completed", ev.name, "campaign_completed")
    check("Event.campaign_id from payload.campaign.id", ev.campaign_id, "502999")
    check("Event.event_id == correlation_id", ev.event_id, completed_payload["correlation_id"])

    pos_payload = fx("webhook_payload_lead_auto_tagged_positive.json")
    ev_pos = to_event(pos_payload)
    check("lead_auto_tagged_positive -> lead_interested", ev_pos.name, "lead_interested")
    check("positive Event.campaign_id", ev_pos.campaign_id, "502991")
    check("positive Event.event_id == correlation_id", ev_pos.event_id, pos_payload["correlation_id"])
    check("positive Event.interest is the canonical Attio value (events.REPLY_SENTIMENT)",
          ev_pos.interest, "Interested")

    neg_payload = fx("webhook_payload_lead_auto_tagged_negative.json")
    ev_neg = to_event(neg_payload)
    check("lead_auto_tagged_negative -> lead_not_interested", ev_neg.name, "lead_not_interested")
    check("negative Event.interest is the canonical Attio value",
          ev_neg.interest, "Not interested")

    for ev in (ev, ev_pos, ev_neg):
        check(f"{ev.name} is in provider.SEND_EVENTS", ev.name in provider.SEND_EVENTS, True)


def test_to_event_accepts_both_auto_tag_spellings():
    # Confirmed finding: `to_event` had no alias map, so the REAL delivered
    # enum names (decisions.md 2026-09-16 18:26(d):
    # LEAD_AUTO_TAGGED_INTERESTED / _NOT_INTERESTED, ids 79925/79923 — the
    # August-guessed POSITIVE/NEGATIVE spelling was rejected 400 when
    # actually registering the webhook) fell through to `None`, silently
    # dropping every positive/negative auto-tag event a live delivery
    # would actually send.
    pos_real = to_event(fx("webhook_payload_lead_auto_tagged_interested.json"))
    pos_guessed = to_event(fx("webhook_payload_lead_auto_tagged_positive.json"))
    check("the real delivered spelling (LEAD_AUTO_TAGGED_INTERESTED) no "
          "longer returns None", pos_real is None, False)
    check("both spellings resolve to the identical Event.name", pos_real.name, pos_guessed.name)
    check("both spellings resolve to the identical Event.interest",
          pos_real.interest, pos_guessed.interest)

    neg_real = to_event(fx("webhook_payload_lead_auto_tagged_not_interested.json"))
    neg_guessed = to_event(fx("webhook_payload_lead_auto_tagged_negative.json"))
    check("the real delivered spelling (LEAD_AUTO_TAGGED_NOT_INTERESTED) no "
          "longer returns None", neg_real is None, False)
    check("both spellings resolve to the identical Event.name", neg_real.name, neg_guessed.name)
    check("both spellings resolve to the identical Event.interest",
          neg_real.interest, neg_guessed.interest)


def test_verify_webhook_always_true_heyreach_signs_nothing():
    p = HeyReachProvider(api_key="", dry_run=True)
    check("any headers, any body -> True", p.verify_webhook({"X-Anything": "1"}, b"whatever"), True)
    check("empty headers, empty body -> True", p.verify_webhook({}, b""), True)
    check("None-ish headers -> True", p.verify_webhook(None, b"{}"), True)


def test_drift_guard_events_vocab_matches_events_module():
    check("heyreach.HEYREACH_EVENTS == events.HEYREACH_EVENTS",
          HEYREACH_EVENTS, events_mod.HEYREACH_EVENTS)
    check("heyreach.HEYREACH_EVENT_ALIASES == events.HEYREACH_EVENT_ALIASES",
          HEYREACH_EVENT_ALIASES, events_mod.HEYREACH_EVENT_ALIASES)
    check("heyreach.HEYREACH_IGNORED == events.HEYREACH_IGNORED",
          HEYREACH_IGNORED, events_mod.HEYREACH_IGNORED)


# ══════════════════════════════════════════════════════════════ hygiene

def test_redact_blanks_k_and_api_key_leaves_others():
    webhooks = fx("webhooks_get_all.json")
    k_url = webhooks["items"][0]["webhookUrl"]
    check("the fixture's own real webhookUrl actually carries k=", "k=" in k_url, True)
    redacted_k = redact(k_url)
    check("redact() blanks the k= value", "k=REDACTED_SECRET" in redacted_k, False)
    check("redact() leaves the k= marker itself and the rest of the URL",
          redacted_k.startswith("https://gtm-ingest.vercel.app/api/webhook?source=heyreach&k="), True)

    api_key_url = webhooks["items"][-1]["webhookUrl"]
    check("the synthetic entry carries api_key=", "api_key=" in api_key_url, True)
    redacted_api = redact(api_key_url)
    check("redact() blanks the api_key= value", "api_key=REDACTED_SECRET" in redacted_api, False)

    neither = "https://example.com/webhook?source=other"
    check("a URL with neither k= nor api_key= is left unchanged", redact(neither), neither)


def test_implements_every_protocol_method():
    p = HeyReachProvider(api_key="", dry_run=True)
    for method in ("campaign", "campaigns", "create_campaign", "rename_campaign",
                  "update_campaign", "activate", "set_sequence", "accounts",
                  "assign_accounts", "add_lead", "campaigns_holding", "pause_lead",
                  "unsubscribe_lead", "analytics", "lead_cap", "verify_webhook",
                  "normalise_event"):
        check(f"HeyReachProvider has {method}()", hasattr(p, method) and callable(getattr(p, method)), True)
    for attr in ("name", "api_key", "dry_run", "pushes_skipped", "reactivations"):
        check(f"HeyReachProvider has attribute {attr}", hasattr(p, attr), True)
    check("HeyReachProvider.name == 'heyreach'", p.name, "heyreach")


def test_lead_cap_none_and_analytics_leads_count_is_none_not_zero():
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    check("lead_cap(10_000) is None (no documented workspace cap)", p.lead_cap(10_000), None)

    router = _router({("POST", "/stats/GetOverallStats"): {
        "overallStats": {"connectionsSent": 5, "messagesSent": 2}, "byDayStats": []}})
    p._request = router
    p.campaigns = lambda: [Campaign(id="1"), Campaign(id="2")]
    rows = p.analytics()
    check("analytics() returns at least one row", len(rows) >= 1, True)
    for row in rows:
        check("leads_count is None, never 0 (HeyReach has no lead-count concept)",
              row.get("leads_count"), None)
        check("contacted_count key is present", "contacted_count" in row, True)


def test_analytics_row_matches_live_overall_stats():
    stats = fx("stats_overall_502268.json")
    router = _router({
        ("POST", "/campaign/GetAll"): "campaign_get_all.json",
        ("POST", "/li_account/GetAll"): {"totalCount": 0, "items": []},
        ("POST", "/stats/GetOverallStats"): stats,
    })
    p = HeyReachProvider(api_key="test-key", dry_run=False)
    p._request = router
    rows = p.analytics()
    check("analytics() returns one row per campaign (2)", len(rows), 2)
    row = next(r for r in rows if r["campaign_id"] == "502268")
    overall = stats["overallStats"]
    check("connections_sent from the live overall stats", row["connections_sent"], overall["connectionsSent"])
    check("connections_accepted from the live overall stats",
          row["connections_accepted"], overall["connectionsAccepted"])
    check("messages_sent from the live overall stats", row["messages_sent"], overall["messagesSent"])
    check("replies from the live overall stats (totalMessageReplies)",
          row["replies"], overall["totalMessageReplies"])
    check("auto_tagged_interested from the live overall stats",
          row["auto_tagged_interested"], overall["autoTaggedInterested"])
    check("contacted_count mirrors connections_sent", row["contacted_count"], overall["connectionsSent"])
    check("leads_count is None, never 0 (HeyReach has no lead-count concept)",
          row["leads_count"], None)


def _holding_router(per_url: dict):
    """Like `_router`, but keyed on the request body's `profileUrl` (the
    shape `campaigns_holding` sends first and, since nothing here ever
    raises `HeyReachError`, the one it keeps using for every later call in
    the same instance) rather than on path alone — `GetCampaignsForLead`
    is one call PER lead, so a real test needs a different canned response
    per URL, not one fixed response for every call."""
    calls: list[tuple[str, str, dict, object]] = []

    def _request(method, path, body=None, params=None):
        calls.append((method, path, body, params))
        assert method == "POST" and path.startswith("/campaign/GetCampaignsForLead"), (method, path)
        url = (body or {}).get("profileUrl") or (body or {}).get("linkedInProfileUrl")
        return per_url.get(url, {"items": []})

    _request.calls = calls
    return _request


def test_campaigns_holding_keys_and_three_shapes():
    # heyreach._campaign_ids_from_holding's real leniency is two axes: an
    # {"items": [...]} wrapper vs a bare list, and each row spelling its
    # id as `id` or `campaignId`, or being a bare int/str itself — these
    # three shapes exercise each corner of that, per campaigns_for_lead.json's
    # own _note.
    fixtures = fx("campaigns_for_lead.json")

    router_a = _holding_router(fixtures["shape_items_id"])
    p_a = HeyReachProvider(api_key="test-key", dry_run=False)
    p_a._request = router_a
    result_a = p_a.campaigns_holding(["https://www.linkedin.com/in/dana", "https://www.linkedin.com/in/nobody"])
    check("shape A (items-wrapped, id): dana's memberships",
          result_a.get("https://www.linkedin.com/in/dana"), {"502268", "502991"})
    check("shape A: a URL with no membership is omitted", "https://www.linkedin.com/in/nobody" in result_a, False)
    check("shape A: keys are the URL strings as given (not lowercased/altered)",
          list(result_a.keys()), ["https://www.linkedin.com/in/dana"])

    router_b = _holding_router(fixtures["shape_bare_campaignid"])
    p_b = HeyReachProvider(api_key="test-key", dry_run=False)
    p_b._request = router_b
    result_b = p_b.campaigns_holding(["https://www.linkedin.com/in/erin"])
    check("shape B (bare list, campaignId key) parses", result_b.get("https://www.linkedin.com/in/erin"), {"502991"})

    router_c = _holding_router(fixtures["shape_bare_scalar"])
    p_c = HeyReachProvider(api_key="test-key", dry_run=False)
    p_c._request = router_c
    result_c = p_c.campaigns_holding(["https://www.linkedin.com/in/frank"])
    check("shape C (bare list of raw scalar ids) parses",
          result_c.get("https://www.linkedin.com/in/frank"), {"502268"})


# ══════════════════════════════════════════════════════════════ smoke cleanup

def test_smoke_create_incomplete_still_cleans_up_the_leftover_campaign():
    # Confirmed finding: `create_campaign` raises `HeyReachCreateIncomplete`
    # AFTER the campaign already exists on HeyReach's side — `campaign_id`
    # is "always carried so a caller can clean up" (its own docstring). A
    # bare `except Exception` in `_run_smoke` used to swallow that id
    # entirely, so a create that came back merely INCOMPLETE (here: seats
    # never showing up on the read-back) skipped the q7 delete ladder
    # completely, left a live throwaway campaign behind in HeyReach, and
    # never flagged `heyreach:leftover_campaign` or printed the MANUAL
    # CLEANUP NEEDED line. This drives `_run_smoke(smoke_write=True)`
    # end to end against a stub and proves the delete ladder now runs on
    # exactly that campaign id.
    created_name: dict[str, str] = {}
    delete_calls: list = []

    def fake_request(self, method, path, body=None, params=None):
        if method == "POST" and path == "/li_account/GetAll":
            return {"totalCount": 1, "items": [{
                "id": 210622, "linkedInAccountId": 210622, "firstName": "Luka",
                "emailAddress": "luka@example.com", "authIsValid": True,
            }]}
        if method == "POST" and path == "/campaign/GetAll":
            return {"totalCount": 0, "items": []}
        if method == "POST" and path == "/webhooks/GetAllWebhooks":
            return {"items": []}
        if method == "POST" and path == "/campaign/Create":
            created_name["name"] = body["name"]
            return {"id": 999999}
        if method == "GET" and path == "/campaign/GetById":
            # Name verifies, but the seat never shows up on the read-back
            # — the exact shape that makes create_campaign raise
            # HeyReachCreateIncomplete rather than return cleanly.
            return {"id": 999999, "name": created_name.get("name"),
                    "status": "DRAFT", "campaignAccountIds": []}
        if method == "GET" and path == "/campaign/GetCampaignSequence":
            return None
        if method == "DELETE" and path == "/campaign/DeleteCampaign":
            delete_calls.append(params)
            return {}
        raise AssertionError(f"unexpected call in smoke test: {method} {path} {body!r}")

    orig_request = HeyReachProvider._request
    orig_write_report = heyreach.write_report
    orig_key = os.environ.get("HEYREACH_API_KEY")
    HeyReachProvider._request = fake_request
    heyreach.write_report = lambda **kw: (None, {})  # no disk writes from a unit test
    os.environ["HEYREACH_API_KEY"] = "test-key"
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            heyreach._run_smoke(label="test-create-incomplete-cleanup", smoke_write=True)
        output = buf.getvalue()
    finally:
        HeyReachProvider._request = orig_request
        heyreach.write_report = orig_write_report
        if orig_key is None:
            os.environ.pop("HEYREACH_API_KEY", None)
        else:
            os.environ["HEYREACH_API_KEY"] = orig_key

    check("the leftover campaign from an incomplete create IS deleted",
          len(delete_calls), 1)
    if delete_calls:
        check("the delete targets the exact campaign id create_campaign returned",
              delete_calls[0], {"campaignId": 999999})
    check("q4/q5/q6 are all marked NOT ATTEMPTED rather than silently skipped",
          output.count("NOT ATTEMPTED") >= 3, True)


def test_smoke_record_error_uses_api_error_not_unresolved():
    # Confirmed finding: `record_error` (the helper `_run_smoke` calls when
    # a probe RAISES) used to stop `heyreach:unresolved` — the SAME code
    # `record(..., unresolved=True)` uses when the live API answered but
    # the answer was merely inconclusive. `heyreach:api_error` is declared
    # in HEYREACH_SMOKE_REASONS for exactly the "the probe itself raised"
    # case and was never emitted anywhere before this fix.
    def fake_request(self, method, path, body=None, params=None):
        if method == "POST" and path == "/li_account/GetAll":
            raise HeyReachError("POST /li_account/GetAll -> 500 (simulated outage)")
        if method == "POST" and path == "/campaign/GetAll":
            return {"totalCount": 0, "items": []}
        if method == "POST" and path == "/webhooks/GetAllWebhooks":
            return {"items": []}
        raise AssertionError(f"unexpected call in smoke test: {method} {path} {body!r}")

    orig_request = HeyReachProvider._request
    orig_write_report = heyreach.write_report
    orig_key = os.environ.get("HEYREACH_API_KEY")
    captured: dict = {}

    def _fake_write_report(**kw):
        captured.update(kw)
        return None, {}

    HeyReachProvider._request = fake_request
    heyreach.write_report = _fake_write_report
    os.environ["HEYREACH_API_KEY"] = "test-key"
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            heyreach._run_smoke(label="test-record-error", smoke_write=False)
    finally:
        HeyReachProvider._request = orig_request
        heyreach.write_report = orig_write_report
        if orig_key is None:
            os.environ.pop("HEYREACH_API_KEY", None)
        else:
            os.environ["HEYREACH_API_KEY"] = orig_key

    ledger = captured.get("ledger")
    questions_dict = next(s for s in ledger.to_dict() if s["name"] == "questions")
    q2_stop = next(s for s in questions_dict["stopped"] if s["id"] == "q2")
    check("a probe that RAISED stops heyreach:api_error, not heyreach:unresolved",
          q2_stop["reason"], "heyreach:api_error")


def test_smoke_writes_stage_stops_on_a_sequence_mismatch_not_a_clean_pass():
    # Confirmed finding: the writes-stage row for the throwaway smoke
    # campaign used to `pass_on` UNCONDITIONALLY in the delete ladder's
    # `finally` block, even when q4/q5's own sequence round trip came back
    # `round_trip_ok is False` — the exact "design risk #1 was proven
    # broken" case then read as a green write stage (`arrived 1, passed 1,
    # stopped []`), with only the `round_trip_ok` extra and the exit code
    # carrying the truth. Drives `_run_smoke(smoke_write=True)` end to end
    # against a stub whose `GetCampaignSequence` never matches what
    # `set_sequence` sent, on any body shape, and inspects the persisted
    # ledger's own `writes` stage directly.
    created_name: dict[str, str] = {}

    def fake_request(self, method, path, body=None, params=None):
        if method == "POST" and path == "/li_account/GetAll":
            return {"totalCount": 1, "items": [{
                "id": 210622, "linkedInAccountId": 210622, "firstName": "Luka",
                "emailAddress": "luka@example.com", "authIsValid": True,
            }]}
        if method == "POST" and path == "/campaign/GetAll":
            return {"totalCount": 0, "items": []}
        if method == "POST" and path == "/webhooks/GetAllWebhooks":
            return {"items": []}
        if method == "POST" and path == "/campaign/Create":
            created_name["name"] = body["name"]
            return {"id": 999999}
        if method == "GET" and path == "/campaign/GetById":
            # Seats verify clean (matches account_ids) so create_campaign
            # itself completes — this test is about the LATER sequence
            # write, not a repeat of the incomplete-create test above.
            return {"id": 999999, "name": created_name.get("name"),
                    "status": "DRAFT", "campaignAccountIds": [210622]}
        if method == "POST" and path == "/campaign/UpdateSequence":
            return {"ok": True}
        if method == "GET" and path == "/campaign/GetCampaignSequence":
            # No shape's write ever actually took, on any candidate body —
            # every read-back comes back empty.
            return None
        if method == "POST" and path == "/campaign/StartCampaign":
            return {"ok": True}
        if method == "POST" and path == "/campaign/PauseCampaign":
            return {}
        if method == "DELETE" and path == "/campaign/DeleteCampaign":
            return {}
        raise AssertionError(f"unexpected call in smoke test: {method} {path} {body!r}")

    orig_request = HeyReachProvider._request
    orig_write_report = heyreach.write_report
    orig_key = os.environ.get("HEYREACH_API_KEY")
    captured: dict = {}

    def _fake_write_report(**kw):
        captured.update(kw)
        return None, {}

    HeyReachProvider._request = fake_request
    heyreach.write_report = _fake_write_report
    os.environ["HEYREACH_API_KEY"] = "test-key"
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            exit_code = heyreach._run_smoke(label="test-sequence-mismatch", smoke_write=True)
    finally:
        HeyReachProvider._request = orig_request
        heyreach.write_report = orig_write_report
        if orig_key is None:
            os.environ.pop("HEYREACH_API_KEY", None)
        else:
            os.environ["HEYREACH_API_KEY"] = orig_key

    check("a run whose only write never verified exits non-zero", exit_code, 1)
    ledger = captured.get("ledger")
    writes_dict = next(s for s in ledger.to_dict() if s["name"] == "writes")
    check("the writes row does NOT read as a clean pass", writes_dict["passed"], 0)
    stopped_reasons = {s["reason"] for s in writes_dict["stopped"]}
    check("the writes row stops heyreach:sequence_failed instead of a silent pass",
          "heyreach:sequence_failed" in stopped_reasons, True)


# ---------------------------------------------------------------- run all

TESTS = (
    test_no_network_guard,
    test_api_key_never_falls_back_to_env_when_explicitly_empty,
    test_build_sequence_tree_golden_4step,
    test_build_sequence_tree_note_lands_in_both_fields,
    test_build_sequence_tree_fallback_message_is_variable_free,
    test_build_sequence_tree_note_and_view_profile_matches_golden_fixture,
    test_build_sequence_tree_refuses_an_oversized_note,
    test_sequence_tree_round_trip,
    test_read_sequence_tree_on_live_branching_tree,
    test_to_heyreach_delays_and_back,
    test_last_message_delay_always_zero_from_reader,
    test_build_sequence_tree_refuses_multi_variant_message,
    test_token_rewrite_double_to_single_and_back,
    test_accept_wait_days_default_is_seven,
    test_accept_wait_days_override_ten,
    test_accept_wait_days_out_of_range_refused,
    test_accept_wait_days_round_trip_preserves_both_delays,
    test_accept_wait_days_read_off_the_real_wire_field,
    test_step_bridge_round_trips_canonical_spec,
    test_set_sequence_accepts_steps_or_sequence_identically,
    test_flatten_for_compare_includes_request_delay_after_days,
    test_flatten_for_compare_includes_accept_wait_days_separately,
    test_set_sequence_catches_a_heyreach_side_request_delay_normalisation,
    test_set_sequence_pins_shape_only_after_read_back_passes_and_falls_through_on_mismatch,
    test_lead_payload_keeps_profile_url_byte_for_byte,
    test_lead_payload_requires_a_profile_url,
    test_custom_user_fields_ordering_and_dropped_empties,
    test_add_leads_batches_100_and_round_robins_seats,
    test_add_leads_round_robin_persists_across_separate_add_lead_calls,
    test_add_leads_request_body_matches_golden_fixture,
    test_add_leads_summarizes_the_documented_response_shape,
    test_add_leads_sender_first_name_without_sender_id_is_refused,
    test_add_lead_raises_on_a_reported_failure_instead_of_returning_false,
    test_pause_lead_resolves_profile_url_via_campaign_leads,
    test_add_leads_dry_run_makes_zero_requests_and_counts_skipped,
    test_write_methods_make_zero_requests_in_dry_run,
    test_write_methods_make_zero_requests_with_no_key_even_when_not_dry_run,
    test_unsubscribe_lead_never_writes_in_any_combination,
    test_assemble_campaign_status_and_senders,
    test_status_word_all_eight_and_unknown,
    test_create_campaign_refuses_a_51_char_name,
    test_create_campaign_sends_linkedin_account_ids_under_the_apis_own_spelling,
    test_update_campaign_refuses_status_and_route_patch_splits,
    test_read_back_value_translates_the_nested_raw_shape,
    test_update_campaign_verifies_against_the_nested_raw_read_shape,
    test_edit_and_recover_active_pauses_and_resumes,
    test_edit_and_recover_scheduled_restarts_instead_of_pausing,
    test_rename_campaign_pauses_and_resumes_an_active_campaign,
    test_rename_campaign_scheduled_restarts_instead_of_pausing,
    test_campaigns_pages_and_stops_on_short_page,
    test_campaigns_parses_the_real_two_campaign_body,
    test_accounts_returns_empty_dict_honestly_on_live_zero_seats,
    test_request_sends_key_as_header_never_in_url,
    test_backoff_on_429_then_gives_up,
    test_throttle_spaces_calls_and_honours_env_override,
    test_to_event_ignored_and_no_send_events_equivalent,
    test_to_event_campaign_completed_and_auto_tags,
    test_to_event_accepts_both_auto_tag_spellings,
    test_verify_webhook_always_true_heyreach_signs_nothing,
    test_drift_guard_events_vocab_matches_events_module,
    test_redact_blanks_k_and_api_key_leaves_others,
    test_implements_every_protocol_method,
    test_lead_cap_none_and_analytics_leads_count_is_none_not_zero,
    test_analytics_row_matches_live_overall_stats,
    test_campaigns_holding_keys_and_three_shapes,
    test_smoke_create_incomplete_still_cleans_up_the_leftover_campaign,
    test_smoke_record_error_uses_api_error_not_unresolved,
    test_smoke_writes_stage_stops_on_a_sequence_mismatch_not_a_clean_pass,
)


def main(argv: list[str] | None = None) -> int:
    for fn in TESTS:
        fn()

    if FAILURES:
        print(f"{len(FAILURES)} FAILED\n")
        for f in FAILURES:
            print(f"  - {f}\n")
        return 1
    print(f"all {len(TESTS)} heyreach (WPL1) tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
